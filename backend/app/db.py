import logging
from collections.abc import Iterator

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings

_connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
engine = create_engine(settings.database_url, connect_args=_connect_args)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


logger = logging.getLogger(__name__)


def describe_database() -> str:
    """host:port/name of the configured database, without credentials, for the startup log."""
    url = engine.url
    where = url.host or "local file"
    port = f":{url.port}" if url.port else ""
    return f"{url.get_backend_name()} {where}{port}/{url.database}"


def _sql_default(col, neutral: dict) -> str:
    """A literal DEFAULT for an added column, taken from the model's own Python default when it has one."""
    d = col.default.arg if col.default is not None else None
    if callable(d):
        try:
            d = d(None)  # SQLAlchemy wraps a plain callable (e.g. `list`) so that it takes a context argument
        except Exception:  # noqa: BLE001 - no usable default; fall back to the type's neutral value
            d = None
    if d is None:
        try:
            return neutral.get(col.type.python_type, "NULL")
        except NotImplementedError:
            return "NULL"
    if isinstance(d, (list, dict)):
        return "'[]'" if isinstance(d, list) else "'{}'"
    if isinstance(d, bool):
        return "true" if d else "false"
    if isinstance(d, (int, float)):
        return str(d)
    return "'" + str(d).replace("'", "''") + "'"


def add_missing_columns() -> list[str]:
    """Add columns that a model has but the existing table lacks (POC schema changes without a manual reset).

    Only ever adds nullable columns with a neutral default; it never drops or rewrites anything."""
    added: list[str] = []
    insp = inspect(engine)
    neutral = {list: "'[]'", dict: "'{}'", str: "''", int: "0", float: "0", bool: "false"}
    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            if not insp.has_table(table.name):
                continue
            have = {c["name"] for c in insp.get_columns(table.name)}
            for col in table.columns:
                if col.name in have:
                    continue
                default = _sql_default(col, neutral)
                kind = col.type.compile(engine.dialect)
                ddl = f'ALTER TABLE "{table.name}" ADD COLUMN "{col.name}" {kind} DEFAULT {default}'
                conn.execute(text(ddl))
                added.append(f"{table.name}.{col.name}")
    if added:
        logger.warning("added missing columns: %s", ", ".join(added))
    return added
