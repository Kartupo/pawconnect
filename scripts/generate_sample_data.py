"""Build the PawConnect demo seed from the original Rover CSV export."""

import argparse
import csv
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from decimal import Decimal, ROUND_HALF_UP
from itertools import combinations
from pathlib import Path
import random

from werkzeug.security import check_password_hash, generate_password_hash


ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = date(2018, 8, 2)
DEMO_PASSWORD = "PawConnectDemo302!"
COVERED = {"completed", "accepted", "pending"}
CONFIRMED = {"completed", "accepted"}
PAYMENT_STATUS = {"completed": "Paid", "accepted": "Pending"}
CATEGORIES = {
    "boarding": (1, "Boarding", "Overnight care at the sitter's home.", "per_night"),
    "day-care": (2, "Day Care", "Daytime care at the sitter's home.", "per_day"),
    "dog-walking": (3, "Dog Walking", "A scheduled walk in the dog's neighborhood.", "per_visit"),
    "pet-sitting": (4, "Pet Sitting", "Care in the owner's home.", None),
    "drop-in-visit": (5, "Drop-in Visit", "A short home visit for meals or a check-in.", None),
}
LOCATIONS = {
    "İstanbul": ("Kadıköy", "Üsküdar", "Beşiktaş"),
    "Ankara": ("Çankaya", "Yenimahalle"),
    "İzmir": ("Konak", "Karşıyaka"),
}
BIOS = (
    "I plan each walk around your dog's pace and send a short update afterward.",
    "I keep familiar feeding and rest routines and schedule a meet-and-greet before the first stay.",
    "I build in quiet breaks between walks and ask about leash habits before the first visit.",
    "I follow the owner's care notes and send updates at agreed times.",
    "I start with short introductions and like to hear what helps your dog settle in.",
)
HEADERS = {
    "people_person": "id first_name last_name date_joined",
    "pets_pet": (
        "id owner_id name description gender weight birthday size spayed_neutered "
        "house_trained plays_dogs plays_cats plays_children"
    ),
    "services_service": "id provider_id service_type price max_dogs added",
    "conversations_conversation": (
        "id requester_id service_id start_date end_date booking_total added booked_at cancelled_at"
    ),
    "conversations_conversation_pets": "id conversation_id pet_id",
    "conversations_review": "id conversation_id reviewer_id content stars",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_csv(directory, name):
    path = directory / f"{name}.csv"
    with path.open(encoding="utf-8-sig", newline="") as stream:
        # The original exports have a leading blank line.
        header_line = next((line for line in stream if line.strip()), "")
        headers = next(csv.reader([header_line]), [])
        missing = set(HEADERS[name].split()) - set(headers)
        require(headers and len(headers) == len(set(headers)) and not missing,
                f"{path.name}: invalid headers {headers!r}; missing {sorted(missing)}")
        rows = {}
        for row in csv.DictReader(stream, fieldnames=headers):
            require(None not in row and None not in row.values(),
                    f"{path.name}: malformed record near line {row.get('id')!r}")
            key = int(row["id"])
            require(0 < key <= 2_147_483_647 and key not in rows,
                    f"{path.name}: invalid or duplicate ID {key}")
            rows[key] = row
        require(rows, f"{path.name}: no records")
        return rows


def timestamp(value):
    return datetime.fromisoformat(value) if value else None


def noon(day):
    return datetime.combine(day, time(12))


def overlaps(a, b):
    return a[0] < b[1] and b[0] < a[1]


@dataclass(frozen=True)
class Request:
    id: int
    owner: int
    service: int
    sitter: int
    start: datetime
    end: datetime
    created: datetime
    booked: datetime | None
    cancelled: datetime | None
    total: Decimal
    status: str
    pets: tuple[int, ...]
    same_day: bool = False

    @property
    def period(self):
        return self.start, self.end


def source_requests(people, pets, services, conversations, links, reviews, report):
    providers = {int(service["provider_id"]) for service in services.values()}
    require(providers <= people.keys(), "Source service provider missing from people CSV")
    require(len({(s["provider_id"], s["service_type"]) for s in services.values()}) == len(services),
            "Duplicate sitter/category in source services")
    require(all(s["service_type"] in CATEGORIES and CATEGORIES[s["service_type"]][3]
                for s in services.values()), "Unexpected source service category")

    pets_by_booking = defaultdict(list)
    for link in links.values():
        booking_id, pet_id = int(link["conversation_id"]), int(link["pet_id"])
        require(booking_id in conversations and pet_id in pets, "Orphaned source booking-pet link")
        pets_by_booking[booking_id].append(pet_id)

    requests = []
    for key, row in conversations.items():
        owner, service_id = int(row["requester_id"]), int(row["service_id"])
        require(owner in people and service_id in services, f"Rover request {key}: missing owner/service")
        service = services[service_id]
        pet_ids = tuple(sorted(pets_by_booking[key]))
        if (owner in providers or not 1 <= len(pet_ids) <= 10 or len(pet_ids) != len(set(pet_ids))
                or any(int(pets[p]["owner_id"]) != owner for p in pet_ids)):
            report["excluded source requests with invalid role, ownership or pet count"].append(key)
            continue

        start_date, end_date = date.fromisoformat(row["start_date"]), date.fromisoformat(row["end_date"])
        start, end = noon(start_date), noon(end_date)
        created, booked, cancelled = (timestamp(row[c]) for c in ("added", "booked_at", "cancelled_at"))
        if end < start or not created or (booked and booked < created) or (
            cancelled and cancelled < (booked or created)
        ):
            report["excluded source requests with invalid time history"].append(key)
            continue
        same_day = start == end
        if same_day:
            duration = {"boarding": 24, "day-care": 8, "dog-walking": 1}[service["service_type"]]
            end += timedelta(hours=duration)
        if cancelled:
            status = "cancelled"
        elif booked:
            status = "completed" if end.date() < SNAPSHOT else "accepted"
        else:
            status = "pending" if start_date > SNAPSHOT else "rejected"
        requests.append(Request(key, owner, service_id, int(service["provider_id"]), start, end,
                                created, booked, cancelled, Decimal(row["booking_total"]),
                                status, pet_ids, same_day))

    owner_reviews = {}
    for review_id, review in sorted(reviews.items()):
        key = int(review["conversation_id"])
        require(key in conversations, f"Rover review {review_id}: missing conversation")
        if review["reviewer_id"] != conversations[key]["requester_id"]:
            report["provider reviews excluded from candidate pool"].append(review_id)
        elif not 1 <= int(review["stars"]) <= 5 or key in owner_reviews:
            report["out-of-range or duplicate owner reviews excluded"].append(review_id)
        else:
            owner_reviews[key] = (review_id, int(review["stars"]), review["content"] or None)
    return requests, owner_reviews


def sample_requests(requests, reviews, services, rng):
    """Reserve query scenarios, then expand around sitters and owners already in the sample."""
    candidates = sorted(requests, key=lambda request: request.id)
    rng.shuffle(candidates)
    by_sitter = defaultdict(list)
    for request in candidates:
        by_sitter[request.sitter].append(request)
    offered = Counter(int(service["provider_id"]) for service in services.values())

    selected = {}
    owners = set()
    sitters = set()
    confirmed = defaultdict(list)
    status_counts = Counter()
    pet_links = 0

    def compatible(request):
        return request.id not in selected and (
            request.status not in CONFIRMED
            or all(not overlaps(request.period, other.period) for other in confirmed[request.sitter])
        )

    def add(request, conflict=False):
        nonlocal pet_links
        selected[request.id] = request
        owners.add(request.owner)
        sitters.add(request.sitter)
        if request.status in CONFIRMED and not conflict:
            confirmed[request.sitter].append(request)
        status_counts[bucket(request) if not conflict else "rejected"] += 1
        pet_links += len(request.pets)

    def bucket(request):
        if request.status == "completed" and request.id in reviews:
            return "reviewed"
        return request.status

    # Pick a cross-service overlap and a monthly payment example for the same sitter.
    for accepted in candidates:
        if accepted.status != "accepted" or accepted.start.date() <= SNAPSHOT:
            continue
        group = by_sitter[accepted.sitter]
        pending = next((r for r in group if r.status == "pending" and r.service != accepted.service
                        and overlaps(r.period, accepted.period)), None)
        cancelled = next((r for r in group if r.status == "cancelled" and r.booked), None)
        completed = next((r for r in group if r.status == "completed"
                          and r.start.date().replace(day=1) < accepted.start.date().replace(day=1)
                          and not overlaps(r.period, accepted.period)), None)
        if pending and cancelled and completed:
            for request in (accepted, pending, cancelled, completed):
                add(request)
            break
    else:
        raise ValueError("No Rover sitter supports the cross-service overlap and monthly payment examples")

    # Reserve three visible reviews on at least two services for a lower-rated sitter.
    for sitter, group in by_sitter.items():
        if sitter in sitters:
            continue
        eligible = [r for r in group if bucket(r) == "reviewed"]
        trio = next((trio for trio in combinations(eligible, 3)
                     if len({r.service for r in trio}) >= 2
                     and sum(reviews[r.id][1] for r in trio) <= 9
                     and not any(overlaps(a.period, b.period) for a, b in combinations(trio, 2))), None)
        if trio:
            for request in trio:
                add(request)
            visible = {request.id for request in trio}
            break
    else:
        raise ValueError("No lower-rated Rover sitter has three non-overlapping reviewed stays across services")

    # Exercise first-booked conflict resolution with a real pair.
    for first in candidates:
        if first.status not in CONFIRMED or not compatible(first) or first.sitter in sitters:
            continue
        second = next((r for r in by_sitter[first.sitter] if r.status in CONFIRMED
                       and r.booked > first.booked and overlaps(r.period, first.period)), None)
        if second:
            add(first)
            add(second, conflict=True)
            break
    else:
        raise ValueError("No conflicting confirmed Rover requests found")

    for rating in range(1, 6):
        if any(bucket(r) == "reviewed" and reviews[r.id][1] == rating for r in selected.values()
               if r.id != second.id):
            continue
        request = next((r for r in candidates if compatible(r) and bucket(r) == "reviewed"
                        and reviews[r.id][1] == rating), None)
        require(request is not None, f"No compatible owner review with rating {rating}")
        add(request)

    targets = {"reviewed": 30, "completed": 4, "accepted": 7, "cancelled": 5,
               "pending": 17, "rejected": 36}
    # Introduce sitters with mostly two services and connections to the selected owners.
    requests_per_owner = Counter(r.owner for r in candidates)
    while len(sitters) < 30:
        remaining = (sitter for sitter in by_sitter if sitter not in sitters)
        sitter = max(remaining, key=lambda key: (
            sum(r.owner in owners for r in by_sitter[key]),
            offered[key] == 2,
            len(by_sitter[key]),
        ))
        group = by_sitter[sitter]
        add(max(group, key=lambda r: (
            r.owner in owners, targets[bucket(r)] > status_counts[bucket(r)], requests_per_owner[r.owner],
            -len(r.pets),
        )))
        other = [r for r in group if compatible(r) and status_counts[bucket(r)] < targets[bucket(r)]]
        if other:
            add(max(other, key=lambda r: (r.owner in owners, requests_per_owner[r.owner], -len(r.pets))))

    cohort = [r for r in candidates if r.sitter in sitters]
    while len(selected) < sum(targets.values()):
        eligible = [r for r in cohort if compatible(r)]
        require(eligible, "Too few connected Rover requests to complete the sample")
        request = max(eligible, key=lambda r: (
            status_counts[bucket(r)] < targets[bucket(r)],
            r.status in {"pending", "rejected"},
            r.owner in owners,
            len(r.pets) == (2 if pet_links - len(selected) < 20 else 1),
            len(r.pets) < 3,
        ))
        add(request)

    accepted_periods = defaultdict(list)
    for request in selected.values():
        if request.status == "accepted" and request.id != second.id:
            accepted_periods[request.sitter].append(request.period)
    require(any(r.status == "pending" and not any(
        overlaps(r.period, slot) for slot in accepted_periods[r.sitter]
    ) for r in selected.values()), "No pending request with a clear calendar in the selected cohort")
    return selected, visible


def build_sample(source, reference, rng, report):
    people, pets, services, conversations, links, raw_reviews = source.values()
    requests, owner_reviews = source_requests(people, pets, services, conversations, links,
                                              raw_reviews, report)
    selected, always_visible = sample_requests(requests, owner_reviews, services, rng)
    shift = reference - SNAPSHOT

    def shifted(value):
        result = value + shift
        return result.replace(microsecond=0) if isinstance(result, datetime) else result

    # Resolve all selected confirmations in the original order, before shifting or rounding.
    active_periods = defaultdict(list)
    statuses = {}
    for request in sorted(selected.values(), key=lambda r: (r.booked or datetime.max, r.id)):
        status = request.status
        if status in CONFIRMED:
            if any(overlaps(period, request.period) for period in active_periods[request.sitter]):
                status = "rejected"
                report["later conflicting confirmations changed to rejected"].append(request.id)
            else:
                active_periods[request.sitter].append(request.period)
        statuses[request.id] = status
        if request.same_day:
            report["same-day requests given a positive duration"].append(request.id)
        if request.id in owner_reviews and status != "completed":
            report["owner reviews omitted because the booking is not completed"].append(request.id)
    report["valid Rover requests outside the selected cohort"].append(len(requests) - len(selected))

    # Rover only has cancellations after acceptance. Add a cancelled request with no payment.
    pending = next(r for r in selected.values() if statuses[r.id] == "pending")
    synthetic_id = max(conversations) + 1
    selected[synthetic_id] = replace(pending, id=synthetic_id, status="cancelled",
                                    cancelled=pending.created + timedelta(seconds=1))
    statuses[synthetic_id] = "cancelled"
    report["synthetic cancellations before acceptance"].append(synthetic_id)

    sitters = {request.sitter for request in selected.values()}
    owners = {request.owner for request in selected.values()}
    all_providers = {int(s["provider_id"]) for s in services.values()}
    pet_ids = {pet_id for request in selected.values() for pet_id in request.pets}
    extra_pets = [p for p in sorted(pets) if p not in pet_ids and int(pets[p]["owner_id"]) in owners]
    rng.shuffle(extra_pets)
    completed_owners = {r.owner for r in selected.values() if statuses[r.id] == "completed"}
    unbooked_pet = next((p for p in extra_pets if int(pets[p]["owner_id"]) in completed_owners), None)
    if unbooked_pet is not None:
        pet_ids.add(unbooked_pet)
        extra_pets.remove(unbooked_pet)
    pet_ids.update(extra_pets[:max(0, 80 - len(pet_ids))])
    if len(owners) < 50:
        pet_owners = sorted({int(p["owner_id"]) for p in pets.values()} & people.keys()
                            - all_providers - owners)
        owners.update(rng.sample(pet_owners, 50 - len(owners)))

    upcoming = [r for r in selected.values() if statuses[r.id] in {"pending", "accepted"}]
    live_users = {user for r in upcoming for user in (r.owner, r.sitter)}
    inactive_user = min(owners - live_users)
    inactive_pet = min(pet_ids - {pet for r in upcoming for pet in r.pets} - {unbooked_pet})
    cohort_services = {key: s for key, s in services.items() if int(s["provider_id"]) in sitters}
    historical_services = {r.service for r in selected.values() if statuses[r.id] == "completed"}
    inactive_service = min(historical_services - {r.service for r in upcoming})
    admin = max(people) + 1
    data = {}

    data["User"] = [
        dict(user_id=key, first_name=people[key]["first_name"], last_name=people[key]["last_name"],
             email=f"{role}-{key}@example.test", password_hash=generate_password_hash(DEMO_PASSWORD),
             phone=None, role=role, is_active=key != inactive_user,
             created_at=shifted(timestamp(people[key]["date_joined"])))
        for role, ids in (("owner", owners), ("sitter", sitters)) for key in sorted(ids)
    ]
    data["User"].append(dict(user_id=admin, first_name="PawConnect", last_name="Admin",
                             email="admin@example.test", password_hash=generate_password_hash(DEMO_PASSWORD),
                             phone=None, role="admin", is_active=True, created_at=noon(reference)))
    data["Pet"] = []
    for key in sorted(pet_ids):
        p = pets[key]
        weight = (Decimal(p["weight"]) * Decimal("0.45359237")).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        ) if p["weight"] else None
        gender = {"m": "male", "f": "female", "": None}[p["gender"]]
        data["Pet"].append(dict(
            pet_id=key, owner_id=int(p["owner_id"]), name=p["name"], species="Dog", gender=gender,
            birth_date=shifted(date.fromisoformat(p["birthday"])) if p["birthday"] else None,
            weight_kg=weight, size=p["size"] or None, is_spayed_neutered=source_boolean(p["spayed_neutered"]),
            is_house_trained=source_boolean(p["house_trained"]), good_with_dogs=source_boolean(p["plays_dogs"]),
            good_with_cats=source_boolean(p["plays_cats"]), good_with_children=source_boolean(p["plays_children"]),
            description=p["description"] or None, is_active=key != inactive_pet,
        ))
    if unbooked_pet is None:
        pet_id = max(pets) + 1
        owner = min(completed_owners - {inactive_user})
        data["Pet"].append(dict(
            pet_id=pet_id, owner_id=owner, name="Milo", species="Dog", gender="male",
            birth_date=reference - timedelta(days=380), weight_kg=Decimal("11.80"), size="small",
            is_spayed_neutered=None, is_house_trained=True, good_with_dogs=True, good_with_cats=None,
            good_with_children=None, description="Recently adopted. Still settling into his walking routine.",
            is_active=True,
        ))
        report["synthetic unbooked pets for owners with completed bookings"].append(pet_id)

    # Put the example reviewed sitter in a shared market. Cycle the remaining locations.
    example_sitter = selected[min(always_visible)].sitter
    locations = [(city, district) for city, districts in LOCATIONS.items() for district in districts]
    data["SitterProfile"] = []
    for index, key in enumerate([example_sitter] + sorted(sitters - {example_sitter})):
        city, district = locations[index % len(locations)]
        data["SitterProfile"].append(dict(user_id=key, bio=rng.choice(BIOS),
                                          experience_years=rng.randint(1, 16), city=city,
                                          district=district, updated_at=noon(reference)))
    data["ServiceCategory"] = [
        dict(category_id=key, name=name, description=description, is_active=key != 5)
        for key, name, description, _ in CATEGORIES.values()
    ]
    capacities = defaultdict(int)
    for request in selected.values():
        capacities[request.service] = max(capacities[request.service], len(request.pets))
    data["SitterService"] = []
    for key, service in sorted(cohort_services.items()):
        cat, _, _, unit = CATEGORIES[service["service_type"]]
        source_capacity = int(service["max_dogs"])
        capacity = max(source_capacity, capacities[key])
        if capacity != source_capacity:
            report["service capacity increased to preserve all booking pets"].append(
                f"{key} ({source_capacity} to {capacity})"
            )
        data["SitterService"].append(dict(
            service_id=key, sitter_id=int(service["provider_id"]), category_id=cat,
            price=Decimal(service["price"]), price_unit=unit, max_pets=capacity,
            description=None, is_active=key != inactive_service, created_at=shifted(timestamp(service["added"])),
        ))

    periods = defaultdict(list)
    for request in selected.values():
        periods[request.sitter].append((shifted(request.start), shifted(request.end)))
    data["Availability"] = []
    for sitter in sorted(sitters):
        slots = []
        for start, end in sorted(periods[sitter]):
            if slots and start < slots[-1][1]:
                start_before, end_before = slots[-1]
                slots[-1] = (start_before, max(end_before, end))
            else:
                slots.append((start, end))
        # Place five future openings after the sitter's last imported availability.
        first_day = reference + timedelta(days=2)
        if slots:
            first_day = max(first_day, slots[-1][1].date() + timedelta(days=1))
        for offset in (0, 2, 5, 7, 9):
            start = datetime.combine(first_day + timedelta(days=offset), time(rng.choice((8, 9, 13))))
            slots.append((start, start + timedelta(hours=rng.choice((3, 4, 6)))))
        for start, end in slots:
            data["Availability"].append(dict(availability_id=len(data["Availability"]) + 1,
                                            sitter_id=sitter, start_at=start, end_at=end))

    for table in ("Booking", "BookingPet", "Review", "Payment"):
        data[table] = []
    for key, request in sorted(selected.items()):
        status = statuses[key]
        updated = {
            "accepted": request.booked,
            "pending": request.created,
            "rejected": request.booked or max(request.created, request.start),
            "cancelled": request.cancelled,
            "completed": request.end,
        }[status]
        data["Booking"].append(dict(
            booking_id=key, owner_id=request.owner, service_id=request.service,
            start_at=shifted(request.start), end_at=shifted(request.end),
            total_price=request.total, status=status, special_instructions=None,
            created_at=shifted(request.created), updated_at=shifted(updated),
        ))
        data["BookingPet"].extend(dict(booking_id=key, pet_id=p) for p in request.pets)
        if key in owner_reviews and status == "completed":
            review_id, stars, content = owner_reviews[key]
            data["Review"].append(dict(
                review_id=review_id, booking_id=key, rating=stars, comment=content,
                is_visible=True, created_at=shifted(min(request.end + timedelta(hours=4), noon(SNAPSHOT))),
            ))
        payment = PAYMENT_STATUS.get(status)
        if status == "cancelled" and request.booked:
            payment = "Cancelled"
        if payment:
            data["Payment"].append(dict(payment_id=len(data["Payment"]) + 1, booking_id=key,
                                        status=payment, created_at=shifted(request.booked),
                                        paid_at=shifted(request.end) if payment == "Paid" else None))
    hidden = [r for r in data["Review"] if r["booking_id"] not in always_visible
              and sum(other["rating"] == r["rating"] for other in data["Review"]) > 1]
    # Hide a few reviews while retaining visible examples at every star value.
    for review in rng.sample(hidden, min(3, len(hidden))):
        if sum(r["is_visible"] and r["rating"] == review["rating"] for r in data["Review"]) > 1:
            review["is_visible"] = False
    return data, selected


def source_boolean(value):
    return {"0": False, "1": True, "": None}[value]


def indexed(rows, *columns):
    result = {}
    for row in rows:
        key = tuple(row[column] for column in columns) if len(columns) > 1 else row[columns[0]]
        require(key is not None and key not in result, f"Invalid or duplicate {columns}: {key}")
        result[key] = row
    return result


def validate(data, requests, reference):
    users, pets, sitters, categories, services, slots, bookings, booking_pets, reviews, payments = (
        indexed(data[table], *key) for table, key in (
            ("User", ("user_id",)), ("Pet", ("pet_id",)), ("SitterProfile", ("user_id",)),
            ("ServiceCategory", ("category_id",)), ("SitterService", ("service_id",)),
            ("Availability", ("availability_id",)), ("Booking", ("booking_id",)),
            ("BookingPet", ("booking_id", "pet_id")), ("Review", ("review_id",)),
            ("Payment", ("payment_id",)),
        )
    )
    indexed(data["User"], "email")
    indexed(data["ServiceCategory"], "name")
    indexed(data["SitterService"], "sitter_id", "category_id")
    indexed(data["Availability"], "sitter_id", "start_at")
    review_by_booking = indexed(data["Review"], "booking_id")
    payment_by_booking = indexed(data["Payment"], "booking_id")

    varchar = {"first_name": 50, "last_name": 50, "email": 255, "password_hash": 255,
               "phone": 20, "city": 50, "district": 50, "name": 50, "species": 30}
    nullable = {"phone", "gender", "birth_date", "weight_kg", "size", "is_spayed_neutered",
                "is_house_trained", "good_with_dogs", "good_with_cats", "good_with_children",
                "description", "bio", "special_instructions", "comment", "paid_at"}
    for table, rows in data.items():
        for row in rows:
            for column, value in row.items():
                label = f"{table}.{column} in row {next(iter(row.values()))}"
                if value is None:
                    require(column in nullable, f"{label} is required")
                elif column.endswith("_id"):
                    require(type(value) is int and 0 < value <= 2_147_483_647, f"{label} is outside INT range")
                elif isinstance(value, str):
                    if column == "description" and table in {"SitterService", "ServiceCategory"}:
                        limit = 500 if table == "SitterService" else 255
                    else:
                        limit = varchar.get(column)
                    length = len(value) if limit else len(value.encode("utf-8"))
                    require(length <= (limit or 65_535), f"{label} exceeds its column length")
                elif isinstance(value, date):
                    require(value.year >= 1000, f"{label} starts before the MySQL date range")
                if column.startswith(("is_", "good_with_")):
                    require(value is None or type(value) is bool, f"{label} is not Boolean")

    roles = Counter(row["role"] for row in users.values())
    require(set(roles) == {"owner", "sitter", "admin"} and roles["admin"] == 1, "Invalid account roles")
    require(all(check_password_hash(row["password_hash"], DEMO_PASSWORD) for row in users.values()),
            "A demo password hash failed Werkzeug verification")

    def valid_decimal(value, minimum, maximum):
        return (value.is_finite() and minimum <= value <= maximum
                and value == value.quantize(Decimal("0.01")))

    for pet_id, pet in pets.items():
        require(users.get(pet["owner_id"], {}).get("role") == "owner", f"Pet {pet_id}: invalid owner")
        require(pet["species"] == "Dog" and pet["gender"] in {None, "male", "female"}
                and pet["size"] in {None, "small", "medium", "large"}, f"Pet {pet_id}: invalid attributes")
        weight = pet["weight_kg"]
        require(weight is None or valid_decimal(weight, Decimal("0.01"), Decimal("999.99")),
                f"Pet {pet_id}: invalid weight")
    for sitter, profile in sitters.items():
        require(users.get(sitter, {}).get("role") == "sitter", f"SitterProfile {sitter}: invalid account")
        require(profile["district"] in LOCATIONS.get(profile["city"], ()) and 0 <= profile["experience_years"] <= 60,
                f"SitterProfile {sitter}: invalid location or experience")
    category_details = {cat: (name, unit) for cat, name, _, unit in CATEGORIES.values()}
    require({key: row["name"] for key, row in categories.items()} ==
            {key: name for key, (name, _) in category_details.items()}, "Incorrect category mapping")
    for key, service in services.items():
        category = service["category_id"]
        require(service["sitter_id"] in sitters and category in categories, f"Service {key}: missing sitter/category")
        require(service["price_unit"] in {"per_night", "per_day", "per_visit"}
                and service["price_unit"] == category_details[category][1],
                f"Service {key}: invalid category price unit")
        require(valid_decimal(service["price"], Decimal("0.01"), Decimal("999999.99"))
                and 1 <= service["max_pets"] <= 10, f"Service {key}: invalid rate or capacity")

    sitter_slots = defaultdict(list)
    for key, slot in slots.items():
        require(slot["sitter_id"] in sitters and slot["start_at"] < slot["end_at"],
                f"Availability {key}: invalid sitter or period")
        sitter_slots[slot["sitter_id"]].append((slot["start_at"], slot["end_at"]))
    for sitter, periods in sitter_slots.items():
        periods.sort()
        require(all(not overlaps(a, b) for a, b in zip(periods, periods[1:])),
                f"Sitter {sitter} has overlapping availability")

    request_pets = defaultdict(set)
    for booking, pet in booking_pets:
        require(booking in bookings and pet in pets, f"BookingPet {(booking, pet)}: missing booking or pet")
        require(pets[pet]["owner_id"] == bookings[booking]["owner_id"], f"BookingPet {(booking, pet)}: wrong owner")
        require(pets[pet]["birth_date"] is None or pets[pet]["birth_date"] <= bookings[booking]["start_at"].date(),
                f"BookingPet {(booking, pet)}: pet was born after the booking")
        request_pets[booking].add(pet)

    all_confirmed = defaultdict(list)
    accepted = defaultdict(list)
    status_counts = Counter()
    for key, booking in bookings.items():
        request = requests[key]
        owner, service_id = booking["owner_id"], booking["service_id"]
        require(users.get(owner, {}).get("role") == "owner" and service_id in services,
                f"Booking {key}: invalid owner or service")
        service = services[service_id]
        sitter = service["sitter_id"]
        require(request_pets[key] == set(request.pets) and 1 <= len(request_pets[key]) <= service["max_pets"],
                f"Booking {key}: incorrect pets or capacity exceeded")
        start, end = booking["start_at"], booking["end_at"]
        status = booking["status"]
        status_counts[status] += 1
        require(start < end and max(users[owner]["created_at"], service["created_at"]) <= booking["created_at"]
                <= booking["updated_at"], f"Booking {key}: invalid dates")
        require(booking["total_price"] == request.total
                and valid_decimal(booking["total_price"], 0, Decimal("99999999.99")),
                f"Booking {key}: invalid or changed source total")
        require(any(a <= start and end <= b for a, b in sitter_slots[sitter]),
                f"Booking {key}: missing covering slot")
        if status in CONFIRMED:
            all_confirmed[sitter].append((start, end))
        if status in {"accepted", "pending"}:
            require(end >= datetime.combine(reference, time.min)
                    and users[owner]["is_active"] and users[sitter]["is_active"] and service["is_active"]
                    and all(pets[p]["is_active"] for p in request_pets[key]),
                    f"Booking {key}: inactive or expired upcoming booking")
        if status == "accepted":
            accepted[sitter].append((start, end))
        if status == "completed":
            require(end.date() < reference, f"Booking {key}: completed in the future")

        expected = PAYMENT_STATUS.get(status)
        if status == "cancelled" and request.booked:
            expected = "Cancelled"
        payment = payment_by_booking.get(key)
        require((payment["status"] if payment else None) == expected, f"Booking {key}: inconsistent payment history")
        if payment:
            require(booking["created_at"] <= payment["created_at"] <= booking["updated_at"],
                    f"Booking {key}: payment timestamp outside booking history")
            if expected == "Paid":
                require(payment["paid_at"] == end and payment["paid_at"] >= payment["created_at"],
                        f"Booking {key}: invalid paid_at")
            else:
                require(payment["paid_at"] is None, f"Booking {key}: unpaid record has paid_at")

    require(set(status_counts) == COVERED | {"rejected", "cancelled"}, "Missing a booking status")
    require(payment_by_booking.keys() <= bookings.keys(), "Payment references a missing booking")
    for sitter, periods in all_confirmed.items():
        periods.sort()
        require(all(not overlaps(a, b) for a, b in zip(periods, periods[1:])),
                f"Sitter {sitter} has overlapping confirmed bookings")
    for key, review in review_by_booking.items():
        require(key in bookings and bookings[key]["status"] == "completed"
                and bookings[key]["end_at"] <= review["created_at"] and 1 <= review["rating"] <= 5,
                f"Review for booking {key}: invalid status, date or rating")

    return coverage(data, bookings, request_pets, services, sitters, users, sitter_slots, accepted, reference)


def coverage(data, bookings, request_pets, services, sitters, users, slots, accepted, reference):
    """Check meaningful positive and negative cases for the seven Section 9 queries."""
    completed_pets = {p for key, pets in request_pets.items() if bookings[key]["status"] == "completed" for p in pets}
    booked_pets = set().union(*request_pets.values())
    owners_with_completed = {b["owner_id"] for b in bookings.values() if b["status"] == "completed"}
    require(completed_pets and any(p["is_active"] and p["pet_id"] not in booked_pets
                                  and p["owner_id"] in owners_with_completed for p in data["Pet"]),
            "Q-01: need one owner with both a completed booking and an unbooked pet")
    require(any(len(pets) > 1 for pets in request_pets.values()), "Missing a multi-pet booking")

    visible_by_sitter = defaultdict(list)
    reviewed_categories = defaultdict(set)
    all_ratings = []
    for review in data["Review"]:
        service = services[bookings[review["booking_id"]]["service_id"]]
        all_ratings.append(review["rating"])
        if review["is_visible"]:
            visible_by_sitter[service["sitter_id"]].append(review["rating"])
            reviewed_categories[service["sitter_id"]].add(service["category_id"])
    active_services = [s for s in services.values() if s["is_active"] and users[s["sitter_id"]]["is_active"]]
    require({r["rating"] for r in data["Review"] if r["is_visible"]} == set(range(1, 6))
            and any(not r["is_visible"] for r in data["Review"]), "Need visible ratings 1–5 and hidden reviews")
    require(any(len(reviewed_categories[s["sitter_id"]]) >= 2 for s in active_services)
            and any(not visible_by_sitter[s["sitter_id"]] for s in active_services),
            "Q-02: need searchable sitters with cross-service ratings and without ratings")

    require(any({any(overlaps(period, booking) for booking in accepted[sitter])
                 for period in periods if period[0].date() > reference} == {True, False}
                for sitter, periods in slots.items()), "Q-03: need free and occupied future slots for the same sitter")

    market = defaultdict(set)
    for service in active_services:
        market[(sitters[service["sitter_id"]]["city"], service["category_id"],
                service["price_unit"])].add(service["price"])
    require(any(len(prices) >= 2 for prices in market.values()), "Q-04: need distinct prices in a comparable market")

    pending_conflicts = set()
    for booking in bookings.values():
        if booking["status"] == "pending":
            sitter = services[booking["service_id"]]["sitter_id"]
            period = (booking["start_at"], booking["end_at"])
            pending_conflicts.add(any(overlaps(period, other) for other in accepted[sitter]))
    require(pending_conflicts == {True, False}, "Q-05: need pending requests with and without accepted conflicts")

    payments_by_sitter = defaultdict(set)
    for payment in data["Payment"]:
        booking = bookings[payment["booking_id"]]
        sitter = services[booking["service_id"]]["sitter_id"]
        payments_by_sitter[sitter].add((booking["start_at"].date().replace(day=1), payment["status"]))
    require(any(len({month for month, _ in rows}) >= 2
                and {status for _, status in rows} == {"Paid", "Pending", "Cancelled"}
                for rows in payments_by_sitter.values()), "Q-06: need all payment statuses across months for one sitter")

    platform = sum(all_ratings) / len(all_ratings)
    require(any(len(ratings) >= 3 and sum(ratings) / len(ratings) < platform
                for ratings in visible_by_sitter.values()), "Q-07: need a below-average sitter with three reviews")
    for table in ("User", "Pet", "ServiceCategory", "SitterService"):
        require({row["is_active"] for row in data[table]} == {True, False}, f"{table}: missing active/inactive examples")
    return Counter(b["status"] for b in bookings.values()), Counter(p["status"] for p in data["Payment"])


def sql_literal(value):
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, int):
        return str(value)
    if isinstance(value, datetime):
        value = value.isoformat(sep=" ", timespec="seconds")
    elif isinstance(value, date):
        value = value.isoformat()
    if "\\" in value or any(ord(c) < 32 or ord(c) == 127 for c in value):
        # This works both with and without MySQL's NO_BACKSLASH_ESCAPES mode.
        return f"CONVERT(X'{value.encode('utf-8').hex()}' USING utf8mb4)"
    return "'" + value.replace("'", "''") + "'"


def render_sql(data, report, seed, reference):
    parts = [
        "-- PawConnect development sample. Generated from the Rover CSV export.",
        f"-- Sampling seed {seed}. Demo reference date {reference} (Rover snapshot {SNAPSHOT}).",
        "-- Run after creating all ten tables in a fresh, empty database.",
        "-- Running twice against the same database can cause duplicate-key errors.",
        "-- Six schema placeholders in this checkout require their Milestone 2 Section 6 DDL.",
        "-- Dates use the repository's UTC convention. Source booking dates start/end at noon.",
        "-- Same-day requests, if present, use 24h for Boarding, 8h for Day Care, or 1h for Dog Walking.",
        "-- Source timestamps are stored to seconds; review timestamps and moderation flags are generated.",
        "-- Rover service prices and booking totals are preserved. The two admin categories have no offers.",
        "-- Account emails and the administrator are synthetic. Password hashes use fresh Werkzeug salts.",
        "-- The synthetic cancellation before acceptance has no payment.",
        "-- All requests are covered by non-overlapping sitter availability, plus five open slots per sitter.",
    ]
    for reason, values in report.items():
        if reason == "valid Rover requests outside the selected cohort":
            parts.append(f"-- Valid Rover requests outside the selected cohort: {values[0]}.")
        elif values:
            detail = "" if len(values) > 20 else f" ({', '.join(map(str, values))})"
            parts.append(f"-- {reason.capitalize()}: {len(values)}{detail}.")
    parts.extend(["", "SET NAMES utf8mb4;", "START TRANSACTION;"])
    for table, rows in data.items():
        columns = ", ".join(f"`{column}`" for column in rows[0])
        values = ",\n".join("    (" + ", ".join(map(sql_literal, row.values())) + ")" for row in rows)
        parts.extend(["", f"-- {table}: {len(rows)} rows.", f"INSERT INTO `{table}` ({columns}) VALUES", values + ";"])
    parts.extend(["", "COMMIT;", ""])
    return "\n".join(parts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=302)
    parser.add_argument("--reference-date", type=date.fromisoformat, required=True, metavar="YYYY-MM-DD")
    parser.add_argument("--rover-dir", type=Path, default=ROOT / "data" / "rover" / "data",
                        help="directory containing the original Rover CSV files")
    parser.add_argument("--output", type=Path, default=ROOT / "sql" / "seed" / "sample_data.sql")
    args = parser.parse_args()

    try:
        source = {name: read_csv(args.rover_dir, name) for name in HEADERS}
        report = defaultdict(list)
        data, requests = build_sample(source, args.reference_date, random.Random(args.seed), report)
        booking_counts, payment_counts = validate(data, requests, args.reference_date)
        sql = render_sql(data, report, args.seed, args.reference_date)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(sql, encoding="utf-8", newline="\n")
    except (OSError, ValueError, KeyError, OverflowError, ArithmeticError, csv.Error) as error:
        parser.exit(1, f"Sample data generation failed: {error}\n")

    for table, rows in data.items():
        print(f"{table:16} {len(rows):>4}")
    print(f"Bookings by status: {dict(sorted(booking_counts.items()))}")
    print(f"Payments by status: {dict(sorted(payment_counts.items()))}")
    for reason, values in report.items():
        if reason == "valid Rover requests outside the selected cohort":
            print(f"{reason}: {values[0]}")
        else:
            details = f" ({', '.join(map(str, values))})" if len(values) <= 20 else ""
            print(f"{reason}: {len(values)}{details}")
    print(f"Validated schema constraints, business rules, and Q-01 through Q-07 scenarios. Wrote {args.output}")


if __name__ == "__main__":
    main()
