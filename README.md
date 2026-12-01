# Warehouse Management API

Django REST Framework API for the warehouse take-home (5x5 grid, A1 = transfer point).
UI repo: https://github.com/SnehaPoojary20/warehouse_ui

## Requirements
- Python **3.12+** (Django 6.1)

## Local setup
```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                   # then edit: choose your own demo passwords
python manage.py migrate --noinput
python manage.py seed_demo
python manage.py runserver 127.0.0.1:8000 --noreload
```
Health check (no login): `GET /health/`. Tests: `python manage.py test warehouse`.

## Environment variables
| Variable | Purpose | Default |
| --- | --- | --- |
| `SQLITE_PATH` | SQLite file path (local/evaluator) | `./db.sqlite3` |
| `DATABASE_URL` | Postgres URL; when set it replaces SQLite (hosted) | unset |
| `SECRET_KEY` | Django secret | insecure dev key (set it when hosted) |
| `DJANGO_DEBUG` | `1` enables debug | off |
| `DJANGO_ALLOWED_HOSTS` | comma-separated hosts | `127.0.0.1,localhost` |
| `CORS_ALLOWED_ORIGINS` | comma-separated UI origins | `localhost:3000,5173` |
| `CSRF_TRUSTED_ORIGINS` | only needed for `/admin/` over HTTPS | empty |
| `EVAL_{ADMIN,AUDITOR,TECHNICIAN}_{USERNAME,PASSWORD}` | demo accounts read by `seed_demo` | none (no default password) |

## Seeding (`python manage.py seed_demo`)
Idempotent. Creates/updates the 25 locations, one shuttle, the 3 demo users (from the `EVAL_*`
variables; re-running re-syncs their password and role, never duplicates). Sample pallets and
6 days of history are added **only when the database has no pallets**, so existing data is never
overwritten. There is no destructive reset command.

## Local vs hosted
Local uses SQLite. Hosted uses Postgres via `DATABASE_URL` (the host filesystem is ephemeral).
Hosted build: `pip install -r requirements.txt && python manage.py migrate --noinput && python manage.py seed_demo`;
start: `gunicorn warehouse_api.wsgi`. Free tiers may sleep; the first request can be slow.

## API (token auth: `Authorization: Token <token>`)
| Method + path | Roles |
| --- | --- |
| `POST /api/auth/login/` (returns user + `token`), `POST /api/auth/logout/`, `GET /api/me/` | all |
| `GET /api/warehouse/map/`, `GET /api/shuttle/` | all |
| `POST /api/operations/load/`, `POST /api/operations/unload/` | technician, admin |
| `GET /api/dashboard/occupancy/` | auditor, admin |
| `GET/POST /api/users/`, `PATCH/DELETE /api/users/<id>/` | admin |

Roles are `ADMIN`, `AUDITOR`, `TECHNICIAN` in the API. Errors are `{"detail": "<message>"}`.
Admins cannot delete or change the role of their own account.

## Occupancy history
A day's value is the occupied count at the **end of that day (UTC)**. Every load/unload updates
today's row; today is always the live count. A past day with no row had no operations, so it
carries the previous day's value forward. Seeded days are synthetic sample data.
