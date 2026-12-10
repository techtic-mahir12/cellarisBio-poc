from datetime import UTC, datetime


def utcnow() -> datetime:
    """Current UTC time as a naive datetime (what the schema stores). Replaces datetime.utcnow()."""
    return datetime.now(UTC).replace(tzinfo=None)
