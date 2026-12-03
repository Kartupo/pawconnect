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
- Flask with `mysql-connector-python`
- HTML pages generated with Jinja templates

## Repository layout

| Path                 | Contents                                                                                                          |
| -------------------- | ----------------------------------------------------------------------------------------------------------------- |
| `docs/`              | Milestone 2 report and the ER diagram (`PawConnect_ER.drawio`, opens in [diagrams.net](https://app.diagrams.net)) |
| `sql/`               | Database schema, described in [sql/README.md](sql/README.md)                                                      |
| `docker-compose.yml` | MySQL 8 database for development                                                                                  |
| `.env.example`       | Template for the database settings                                                                                |

## Getting started

You need Docker and Python 3.

1. Start the database:

   ```powershell
   docker compose up -d
   ```

2. Copy `.env.example` to `.env`:

   ```powershell
   Copy-Item .env.example .env
   ```

3. Create a virtual environment and install the packages:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python -m pip install -r requirements.txt
   ```

The database settings are the ones in `.env.example`: host `127.0.0.1`, port `3308`, and `pawconnect` as the database name, user, and password.
