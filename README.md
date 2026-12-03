# PawConnect

PawConnect is a website that helps pet owners find pet sitters and dog walkers. Pet owners can look for pet sitters, see what services they offer, check their prices, and book a service.

This is the term project of team PawConnect for BBF 302E Database Systems (Fall 2026).

## What the platform does

| Role       | What this role can do                                                                                               |
| ---------- | ------------------------------------------------------------------------------------------------------------------- |
| Guest      | Search and browse pet sitter profiles, view public reviews, register, and log in.                                   |
| Pet owner  | Manage pet profiles, search for sitters, create and manage bookings, and review a sitter after a completed booking. |
| Pet sitter | Manage a sitter profile, offered services, prices, availability, and booking requests.                              |
| Admin      | Manage user accounts and service categories, moderate reviews, and view booking activity.                           |

## Technology

- MySQL 8 with the InnoDB engine
- Flask with raw SQL via `mysql-connector-python`
- `.env` configuration with `python-dotenv`

## Repository layout

| Path                 | Contents                                                                                                          |
| -------------------- | ----------------------------------------------------------------------------------------------------------------- |
| `docs/`              | Milestone 2 report and the ER diagram (`PawConnect_ER.drawio`, opens in [diagrams.net](https://app.diagrams.net)) |
| `sql/`               | Database schema, described in [sql/README.md](sql/README.md)                                                      |
| `docker-compose.yml` | MySQL 8 database for development                                                                                  |
| `.env.example`       | Template for the database settings                                                                                |
| `app.py`             | Flask welcome and database health endpoints                                                                      |
| `db.py`              | Reusable MySQL connection function                                                                               |

## Getting started

You need Python 3 and access to an existing, populated PawConnect MySQL 8 database.

1. If you already use the Compose database for PawConnect, start it from the repository root:

   ```powershell
   docker compose up -d
   ```

2. If you don't have a `.env`, copy `.env.example` to `.env`:

   ```powershell
   Copy-Item .env.example .env
   ```

   Set `DB_PASSWORD` to your local MySQL user's password and adjust `DB_HOST`, `DB_PORT`, `DB_NAME`, and `DB_USER` as needed. The example uses the Compose host and port (`127.0.0.1:3308`). For the bundled Compose setup, use the `MYSQL_PASSWORD` from `docker-compose.yml`. Flask does not initialize or seed the database.

3. Create a virtual environment and install the packages:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python -m pip install -r requirements.txt
   ```

4. Start Flask from the repository root:

   ```powershell
   .\.venv\Scripts\python -m flask --app app run
   ```

Open `http://127.0.0.1:5000/` for the JSON welcome message. Open
`http://127.0.0.1:5000/api/health/db` to run a raw SQL count query. A successful
response has HTTP 200, `status: "connected"`, and a `counts` object with `User`,
`Pet`, and `SitterProfile` totals. A failed check returns HTTP 503 with a generic
error message.

### Sitter search (FR-06)

With the full schema and sample data loaded, try
`GET /api/sitters?city=İstanbul&district=Üsküdar&category=Boarding&max_price=40&min_rating=4`.
The endpoint returns active offers ranked by average visible rating across all of a sitter's
services. Omit `min_rating` to include unrated sitters. Each result includes the offer price
and unit, average rating and review count. An empty match returns HTTP 200 and an empty list.
