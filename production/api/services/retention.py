"""TTL retention for sessions, TEA BREW tap events and usage counters.

Durations are days from env: TEAVPN_TTL_SESSION_DAYS (after session end/expiry),
TEAVPN_TTL_EVENT_DAYS and TEAVPN_TTL_COUNTER_DAYS (after the last write).
"""
import os
from pymongo.errors import OperationFailure

FIELD = "retention_at"
INDEX = FIELD + "_ttl"


def _days(name, default):
    value = int(os.environ.get(name, default))
    if value < 1:
        raise ValueError(name + " must be a positive number of days")
    return value


def session_days():
    return _days("TEAVPN_TTL_SESSION_DAYS", 30)


def event_days():
    return _days("TEAVPN_TTL_EVENT_DAYS", 180)


def counter_days():
    return _days("TEAVPN_TTL_COUNTER_DAYS", 365)


# retention_at holds a BSON date: session end/expiry or the last counter/event write.
TTL_COLLECTIONS = (
    ("vpn_sessions", session_days),
    ("brew_tap_sessions", session_days),
    ("brew_events", event_days),
    ("xray_traffic_daily", counter_days),
    ("node_traffic_daily", counter_days),
)


def ttl_seconds():
    return {collection: days() * 86400 for collection, days in TTL_COLLECTIONS}


async def ensure_indexes(db):
    for collection, seconds in ttl_seconds().items():
        try:
            await db[collection].create_index(FIELD, expireAfterSeconds=seconds, name=INDEX)
        except OperationFailure as error:
            # 85/86: the TTL index exists with another duration; update it in place.
            if error.code not in (85, 86):
                raise
            await db.command("collMod", collection, index={"name": INDEX, "expireAfterSeconds": seconds})
