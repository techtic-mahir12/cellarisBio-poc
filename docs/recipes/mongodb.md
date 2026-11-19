# Recipe: MongoDB instead of PostgreSQL

Use only if `poc/poc_brief.md` records why (client stack names MongoDB, or the POC becomes a pilot on it).
Postgres JSONB already handles semi-structured data, so that alone is not a reason to switch.

This is more than a connection string: there is no SQLAlchemy and no automatic table creation, models become
Pydantic documents, and tests need a fake or a real container. Keep the same folder layout, eval harness and
make targets.

## 1. docker-compose.yml
Replace the `db` service:
```yaml
services:
  db:
    image: mongo:7
    environment:
      MONGO_INITDB_ROOT_USERNAME: ${MONGO_USER:-poc}
      MONGO_INITDB_ROOT_PASSWORD: ${MONGO_PASSWORD:-poc}
    ports:
      - "27017:27017"
    volumes:
      - mongodata:/data/db

volumes:
  mongodata:
```
Put `MONGO_USER` and `MONGO_PASSWORD` in `.env` (never commit it).

## 2. .env.example
Remove `DATABASE_URL`. Add:
```
MONGODB_URL=mongodb://poc:poc@localhost:27017
MONGODB_DB=poc
```
Update `backend/app/config.py` to match (`mongodb_url`, `mongodb_db`).

## 3. Backend
- `requirements.txt`: remove `sqlalchemy` and `psycopg[binary]`; add `motor`, `beanie`; dev: `mongomock-motor`.
- `app/db.py`: create an `AsyncIOMotorClient(settings.mongodb_url)` and expose `init_db()` that calls
  `init_beanie(database=client[settings.mongodb_db], document_models=[...])`.
- `app/main.py`: call `await init_db()` in the lifespan instead of `Base.metadata.create_all`.
- `app/models.py`: models are `beanie.Document` subclasses (Pydantic fields, `class Settings: name = "..."`).
- Endpoints become `async def` and use Beanie queries instead of a `get_db` session.

## 4. Tests
- Unit tests: `mongomock-motor` (`AsyncMongoMockClient`), passed to `init_beanie` in a fixture.
- Integration tests only: a real container via `docker compose up -d db`. Mark them so `make test` skips them
  unless asked.

## 5. Makefile
Add targets:
- `db-up`: `docker compose up -d db`
- `db-check`: ping the server with motor (`client.admin.command("ping")`), exit non-zero on failure
- `db-reset`: drop the `MONGODB_DB` database. **Refuse unless the URL host is `localhost` or `127.0.0.1`.**

## 6. CLAUDE.md lines to update
- Stack: replace "SQLAlchemy 2, PostgreSQL (SQLite fallback for tests)" with "Motor + Beanie, MongoDB (mongomock-motor for tests)".
- Local services: "`docker compose up -d` (MongoDB)".
- Add the recorded reason from `poc/poc_brief.md`.

## 7. Check
`make setup`, `make test`, `make lint`, `make eval` and `/api/health` all still pass or work.
