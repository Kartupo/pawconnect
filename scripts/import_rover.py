"""Build the PawConnect database from the complete Rover CSV export.

Reads every CSV in data/rover, maps it onto the ten PawConnect tables, inserts the rows through
the connection settings in .env, and then checks the business rules from the Milestone 2 report.

Conversion rules:
- Every Rover person becomes a User. People who offer a service are sitters, everyone else is a pet
  owner. One administrator is added. E-mails are synthetic (<role>-<id>@example.test) and every account
  has the development password PawConnectDemo302!.
- Dates are shifted so that Rover's snapshot date (2018-08-02) becomes the reference date. Requests
  start and end at noon. Weights are converted from pounds to kilograms.
- A request's status comes from Rover's booked_at and cancelled_at: cancelled, completed (booked and
  already over), accepted (booked, not over yet), pending (not booked, starts later), or rejected.
- Confirmations are resolved in the order they were booked. A later confirmation that overlaps an
  earlier one of the same sitter or the same pet is imported as rejected (NFR-04).
- Only reviews written by the pet owner of a completed booking are kept. Payments follow FR-16.
- Every request is covered by an availability slot, and each sitter gets five future openings.
"""

import argparse
import csv
import random
import sys
import time as clock
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from mysql.connector import Error
from werkzeug.security import generate_password_hash

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pawconnect.db import get_db_connection  # noqa: E402

SNAPSHOT = date(2018, 8, 2)
DEMO_PASSWORD = "PawConnectDemo302!"
CONFIRMED = {"accepted", "completed"}
PAYMENT_STATUS = {"completed": "Paid", "accepted": "Pending"}
# Rover service type -> (category_id, name, description, price unit). Categories without a unit have
# no Rover offers. Drop-in Visit is inactive.
CATEGORIES = {
    "boarding": (1, "Boarding", "Overnight care at the sitter's home.", "per_night"),
    "day-care": (2, "Day Care", "Daytime care at the sitter's home.", "per_day"),
    "dog-walking": (3, "Dog Walking", "A scheduled walk in the dog's neighborhood.", "per_visit"),
    "pet-sitting": (4, "Pet Sitting", "Care in the owner's home.", None),
    "drop-in-visit": (5, "Drop-in Visit", "A short home visit for meals or a check-in.", None),
}
SAME_DAY_HOURS = {"boarding": 24, "day-care": 8, "dog-walking": 1}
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
# Rover CSV -> columns that the import needs.
HEADERS = {
    "people_person": "id first_name last_name date_joined",
    "pets_pet": ("id owner_id name description gender weight birthday size spayed_neutered "
                 "house_trained plays_dogs plays_cats plays_children"),
    "services_service": "id provider_id service_type price max_dogs added",
    "conversations_conversation": ("id requester_id service_id start_date end_date booking_total "
                                   "added booked_at cancelled_at"),
    "conversations_conversation_pets": "id conversation_id pet_id",
    "conversations_review": "id conversation_id reviewer_id content stars",
}
TABLES = {
    "User": "user_id, first_name, last_name, email, password_hash, phone, role, is_active, created_at",
    "Pet": ("pet_id, owner_id, name, species, gender, birth_date, weight_kg, size, is_spayed_neutered, "
            "is_house_trained, good_with_dogs, good_with_cats, good_with_children, description, is_active"),
    "SitterProfile": "user_id, bio, experience_years, city, district, updated_at",
    "ServiceCategory": "category_id, name, description, is_active",
    "SitterService": ("service_id, sitter_id, category_id, price, price_unit, max_pets, description, "
                      "is_active, created_at"),
    "Availability": "availability_id, sitter_id, start_at, end_at",
    "Booking": ("booking_id, owner_id, service_id, start_at, end_at, total_price, status, "
                "special_instructions, created_at, updated_at"),
    "BookingPet": "booking_id, pet_id",
    "Review": "review_id, booking_id, rating, comment, is_visible, created_at",
    "Payment": "payment_id, booking_id, status, created_at, paid_at",
}
BATCH = 5000

# Each check counts rows that break a rule. Every count must be 0 after the import.
CHECKS = {
    "Pet owner is not a pet owner account": """
        SELECT COUNT(*) FROM Pet p JOIN User u ON u.user_id = p.owner_id WHERE u.role <> 'owner'""",
    "SitterProfile account is not a sitter": """
        SELECT COUNT(*) FROM SitterProfile s JOIN User u ON u.user_id = s.user_id WHERE u.role <> 'sitter'""",
    "Booking owner is not a pet owner account": """
        SELECT COUNT(*) FROM Booking b JOIN User u ON u.user_id = b.owner_id WHERE u.role <> 'owner'""",
    "Booking without pets": """
        SELECT COUNT(*) FROM Booking b
        WHERE NOT EXISTS (SELECT 1 FROM BookingPet bp WHERE bp.booking_id = b.booking_id)""",
    "Booking pet belongs to another owner": """
        SELECT COUNT(*) FROM BookingPet bp
        JOIN Booking b ON b.booking_id = bp.booking_id
        JOIN Pet p ON p.pet_id = bp.pet_id
        WHERE p.owner_id <> b.owner_id""",
    "Booking has more pets than max_pets": """
        SELECT COUNT(*) FROM (
            SELECT b.booking_id FROM Booking b
            JOIN SitterService ss ON ss.service_id = b.service_id
            JOIN BookingPet bp ON bp.booking_id = b.booking_id
            GROUP BY b.booking_id, ss.max_pets
            HAVING COUNT(*) > ss.max_pets
        ) t""",
    "Overlapping availability slots of a sitter": """
        SELECT COUNT(*) FROM Availability a
        JOIN Availability o ON o.sitter_id = a.sitter_id AND o.availability_id > a.availability_id
        WHERE a.start_at < o.end_at AND o.start_at < a.end_at""",
    "Booking outside the sitter's availability": """
        SELECT COUNT(*) FROM Booking b
        JOIN SitterService ss ON ss.service_id = b.service_id
        WHERE NOT EXISTS (
            SELECT 1 FROM Availability a
            WHERE a.sitter_id = ss.sitter_id AND a.start_at <= b.start_at AND a.end_at >= b.end_at)""",
    "Overlapping confirmed bookings of a sitter": """
        SELECT COUNT(*) FROM Booking a
        JOIN SitterService sa ON sa.service_id = a.service_id
        JOIN SitterService so ON so.sitter_id = sa.sitter_id
        JOIN Booking o ON o.service_id = so.service_id AND o.booking_id > a.booking_id
        WHERE a.status IN ('accepted', 'completed') AND o.status IN ('accepted', 'completed')
          AND a.start_at < o.end_at AND o.start_at < a.end_at""",
    "Overlapping confirmed bookings of a pet": """
        SELECT COUNT(*) FROM BookingPet pa
        JOIN BookingPet po ON po.pet_id = pa.pet_id AND po.booking_id > pa.booking_id
        JOIN Booking a ON a.booking_id = pa.booking_id
        JOIN Booking o ON o.booking_id = po.booking_id
        WHERE a.status IN ('accepted', 'completed') AND o.status IN ('accepted', 'completed')
          AND a.start_at < o.end_at AND o.start_at < a.end_at""",
    "Review of a booking that is not completed": """
        SELECT COUNT(*) FROM Review r JOIN Booking b ON b.booking_id = r.booking_id
        WHERE b.status <> 'completed'""",
    "Payment status does not match the booking": """
        SELECT COUNT(*) FROM Booking b
        LEFT JOIN Payment p ON p.booking_id = b.booking_id
        WHERE (b.status = 'accepted' AND (p.status IS NULL OR p.status <> 'Pending'))
           OR (b.status = 'completed' AND (p.status IS NULL OR p.status <> 'Paid'))
           OR (b.status IN ('pending', 'rejected') AND p.payment_id IS NOT NULL)
           OR (b.status = 'cancelled' AND p.status IS NOT NULL AND p.status <> 'Cancelled')""",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_csv(directory, name):
    path = directory / f"{name}.csv"
    with path.open(encoding="utf-8-sig", newline="") as stream:
        # The Rover exports start with a blank line.
        header_line = next((line for line in stream if line.strip()), "")
        headers = next(csv.reader([header_line]), [])
        missing = set(HEADERS[name].split()) - set(headers)
        require(headers and not missing, f"{path.name}: missing columns {sorted(missing)}")
        rows = {}
        for row in csv.DictReader(stream, fieldnames=headers):
            require(None not in row and None not in row.values(), f"{path.name}: malformed record {row.get('id')!r}")
            key = int(row["id"])
            require(0 < key <= 2_147_483_647 and key not in rows, f"{path.name}: invalid or duplicate ID {key}")
            rows[key] = row
        require(rows, f"{path.name}: no records")
        return rows


def timestamp(value):
    return datetime.fromisoformat(value) if value else None


def noon(day):
    return datetime.combine(day, time(12))


def overlaps(a, b):
    return a[0] < b[1] and b[0] < a[1]


def flag(value):
    return {"0": False, "1": True, "": None}[value]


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

    @property
    def period(self):
        return self.start, self.end


def read_requests(people, pets, services, conversations, links, report):
    providers = {int(s["provider_id"]) for s in services.values()}
    require(providers <= people.keys(), "A service provider is missing from people_person.csv")
    require(all(CATEGORIES.get(s["service_type"], (0, 0, 0, None))[3] for s in services.values()),
            "Unexpected Rover service type")
    require(len({(s["provider_id"], s["service_type"]) for s in services.values()}) == len(services),
            "A sitter offers the same service type twice")

    pets_by_request = defaultdict(list)
    for link in links.values():
        key, pet = int(link["conversation_id"]), int(link["pet_id"])
        require(key in conversations and pet in pets, f"Pet link {link['id']}: missing request or pet")
        pets_by_request[key].append(pet)

    requests = []
    for key, row in conversations.items():
        owner, service_id = int(row["requester_id"]), int(row["service_id"])
        require(owner in people and service_id in services, f"Request {key}: missing owner or service")
        service = services[service_id]
        pet_ids = tuple(sorted(pets_by_request[key]))
        if (owner in providers or not 1 <= len(pet_ids) <= 10 or len(pet_ids) != len(set(pet_ids))
                or any(int(pets[p]["owner_id"]) != owner for p in pet_ids)):
            report["requests skipped: owner is a sitter, wrong pet count, or another owner's pet"].append(key)
            continue
        start = noon(date.fromisoformat(row["start_date"]))
        end = noon(date.fromisoformat(row["end_date"]))
        created, booked, cancelled = (timestamp(row[c]) for c in ("added", "booked_at", "cancelled_at"))
        if end < start or (booked and booked < created) or (cancelled and cancelled < (booked or created)):
            report["requests skipped: invalid time history"].append(key)
            continue
        if start == end:
            end += timedelta(hours=SAME_DAY_HOURS[service["service_type"]])
            report["same-day requests given a positive duration"].append(key)
        if cancelled:
            status = "cancelled"
        elif booked:
            status = "completed" if end.date() < SNAPSHOT else "accepted"
        else:
            status = "pending" if start.date() > SNAPSHOT else "rejected"
        requests.append(Request(key, owner, service_id, int(service["provider_id"]), start, end, created,
                                booked, cancelled, Decimal(row["booking_total"]), status, pet_ids))
    return requests


def read_owner_reviews(reviews, conversations, report):
    owner_reviews = {}
    for review_id, review in sorted(reviews.items()):
        key = int(review["conversation_id"])
        require(key in conversations, f"Review {review_id}: missing request")
        if review["reviewer_id"] != conversations[key]["requester_id"]:
            report["reviews skipped: written by the sitter"].append(review_id)
        elif not 1 <= int(review["stars"]) <= 5 or key in owner_reviews:
            report["reviews skipped: rating out of range or second review"].append(review_id)
        else:
            owner_reviews[key] = (review_id, int(review["stars"]), review["content"] or None)
    return owner_reviews


def build(source, reference, rng, report):
    people, pets, services, conversations, links, reviews = (source[name] for name in HEADERS)
    requests = read_requests(people, pets, services, conversations, links, report)
    owner_reviews = read_owner_reviews(reviews, conversations, report)
    shift = reference - SNAPSHOT

    def shifted(value):
        if value is None:
            return None
        result = value + shift
        return result.replace(microsecond=0) if isinstance(result, datetime) else result

    # Resolve confirmations in the order they were booked (NFR-04).
    sitter_periods = defaultdict(list)
    pet_periods = defaultdict(list)
    statuses = {}
    for request in sorted(requests, key=lambda r: (r.booked or datetime.max, r.id)):
        status = request.status
        if status in CONFIRMED:
            if any(overlaps(p, request.period) for p in sitter_periods[request.sitter]):
                status = "rejected"
                report["later confirmations overlapping the same sitter, imported as rejected"].append(request.id)
            elif any(overlaps(p, request.period) for pet in request.pets for p in pet_periods[pet]):
                status = "rejected"
                report["later confirmations overlapping the same pet, imported as rejected"].append(request.id)
            else:
                sitter_periods[request.sitter].append(request.period)
                for pet in request.pets:
                    pet_periods[pet].append(request.period)
        statuses[request.id] = status
        if request.id in owner_reviews and status != "completed":
            report["reviews skipped: booking is not completed"].append(request.id)

    providers = {int(s["provider_id"]) for s in services.values()}
    # One hash for all accounts: hashing 64,000 passwords one by one would take most of an hour.
    password_hash = generate_password_hash(DEMO_PASSWORD)
    rows = {table: [] for table in TABLES}

    for key in sorted(people):
        person = people[key]
        role = "sitter" if key in providers else "owner"
        rows["User"].append((key, person["first_name"], person["last_name"], f"{role}-{key}@example.test",
                             password_hash, None, role, True, shifted(timestamp(person["date_joined"]))))
    rows["User"].append((max(people) + 1, "PawConnect", "Admin", "admin@example.test", password_hash, None,
                         "admin", True, noon(reference)))

    for key in sorted(pets):
        p = pets[key]
        weight = (Decimal(p["weight"]) * Decimal("0.45359237")).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP) if p["weight"] else None
        rows["Pet"].append((
            key, int(p["owner_id"]), p["name"], "Dog", {"m": "male", "f": "female", "": None}[p["gender"]],
            shifted(date.fromisoformat(p["birthday"])) if p["birthday"] else None, weight, p["size"] or None,
            flag(p["spayed_neutered"]), flag(p["house_trained"]), flag(p["plays_dogs"]),
            flag(p["plays_cats"]), flag(p["plays_children"]), p["description"] or None, True,
        ))

    # Rover has no locations or bios, so these are generated.
    locations = [(city, district) for city, districts in LOCATIONS.items() for district in districts]
    for key in sorted(providers):
        city, district = rng.choice(locations)
        rows["SitterProfile"].append((key, rng.choice(BIOS), rng.randint(1, 16), city, district, noon(reference)))

    for category_id, name, description, _ in CATEGORIES.values():
        rows["ServiceCategory"].append((category_id, name, description, category_id != 5))

    capacities = defaultdict(int)
    for request in requests:
        capacities[request.service] = max(capacities[request.service], len(request.pets))
    for key in sorted(services):
        service = services[key]
        category_id, _, _, unit = CATEGORIES[service["service_type"]]
        capacity = max(int(service["max_dogs"]), capacities[key])
        if capacity != int(service["max_dogs"]):
            report["services whose max_pets was raised to fit their requests"].append(key)
        rows["SitterService"].append((key, int(service["provider_id"]), category_id, Decimal(service["price"]),
                                      unit, capacity, None, True, shifted(timestamp(service["added"]))))

    # Cover every request with a slot (overlapping periods are merged), then add five future openings.
    periods = defaultdict(list)
    for request in requests:
        periods[request.sitter].append((shifted(request.start), shifted(request.end)))
    for sitter in sorted(providers):
        slots = []
        for start, end in sorted(periods[sitter]):
            if slots and start < slots[-1][1]:
                slots[-1] = (slots[-1][0], max(slots[-1][1], end))
            else:
                slots.append((start, end))
        first_day = reference + timedelta(days=2)
        if slots:
            first_day = max(first_day, slots[-1][1].date() + timedelta(days=1))
        for offset in (0, 2, 5, 7, 9):
            start = datetime.combine(first_day + timedelta(days=offset), time(rng.choice((8, 9, 13))))
            slots.append((start, start + timedelta(hours=rng.choice((3, 4, 6)))))
        for start, end in slots:
            rows["Availability"].append((len(rows["Availability"]) + 1, sitter, start, end))

    for request in sorted(requests, key=lambda r: r.id):
        key, status = request.id, statuses[request.id]
        updated = {
            "accepted": request.booked,
            "pending": request.created,
            "rejected": request.booked or max(request.created, request.start),
            "cancelled": request.cancelled,
            "completed": request.end,
        }[status]
        rows["Booking"].append((key, request.owner, request.service, shifted(request.start), shifted(request.end),
                                request.total, status, None, shifted(request.created), shifted(updated)))
        rows["BookingPet"].extend((key, pet) for pet in request.pets)
        if key in owner_reviews and status == "completed":
            review_id, stars, content = owner_reviews[key]
            created = shifted(min(request.end + timedelta(hours=4), noon(SNAPSHOT)))
            rows["Review"].append((review_id, key, stars, content, True, created))
        payment = PAYMENT_STATUS.get(status)
        if status == "cancelled" and request.booked:
            payment = "Cancelled"
        if payment:
            rows["Payment"].append((len(rows["Payment"]) + 1, key, payment, shifted(request.booked),
                                    shifted(request.end) if payment == "Paid" else None))
    return rows


def create_tables(cursor):
    for table in reversed(list(TABLES)):
        cursor.execute(f"DROP TABLE IF EXISTS `{table}`")
    for path in sorted((ROOT / "sql" / "schema").glob("*.sql")):
        cursor.execute(path.read_text(encoding="utf-8"))


def load(connection, rows):
    with connection.cursor() as cursor:
        for table, columns in TABLES.items():
            placeholders = ", ".join(["%s"] * len(columns.split(",")))
            sql = f"INSERT INTO `{table}` ({columns}) VALUES ({placeholders})"
            for start in range(0, len(rows[table]), BATCH):
                cursor.executemany(sql, rows[table][start:start + BATCH])
            print(f"  {table:16} {len(rows[table]):>7} rows")
    connection.commit()


def verify(connection):
    failures = 0
    with connection.cursor() as cursor:
        for name, sql in CHECKS.items():
            cursor.execute(sql)
            count = cursor.fetchone()[0]
            failures += bool(count)
            print(f"  {'ok  ' if not count else 'FAIL'} {name}: {count}")
    return failures


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--reference-date", type=date.fromisoformat, default=date(2026, 12, 3), metavar="YYYY-MM-DD",
                        help="date that replaces Rover's 2018-08-02 snapshot (default: 2026-12-03)")
    parser.add_argument("--seed", type=int, default=302, help="random seed for sitter locations, bios and slots")
    parser.add_argument("--rover-dir", type=Path, default=ROOT / "data" / "rover",
                        help="directory with the Rover CSV files (default: data/rover)")
    args = parser.parse_args()

    began = clock.perf_counter()
    try:
        source = {name: read_csv(args.rover_dir, name) for name in HEADERS}
        report = defaultdict(list)
        rows = build(source, args.reference_date, random.Random(args.seed), report)
    except (OSError, ValueError, KeyError, ArithmeticError, csv.Error) as error:
        parser.exit(1, f"Reading the Rover CSVs failed: {error}\n")

    print(f"Read the Rover CSVs from {args.rover_dir}.")
    for reason, values in report.items():
        print(f"  {reason}: {len(values)}")

    try:
        with get_db_connection() as connection:
            with connection.cursor() as cursor:
                create_tables(cursor)
            print("Dropped and recreated the ten tables from sql/schema.")
            print("Loading:")
            load(connection, rows)
            print("Checking the business rules:")
            failures = verify(connection)
    except (Error, KeyError, ValueError) as error:
        parser.exit(1, f"Import failed: {error}\n")

    statuses = Counter(row[6] for row in rows["Booking"])
    print(f"Bookings by status: {dict(sorted(statuses.items()))}")
    print(f"Finished in {clock.perf_counter() - began:.0f} s.")
    if failures:
        parser.exit(1, f"{failures} rule check(s) failed.\n")


if __name__ == "__main__":
    main()
