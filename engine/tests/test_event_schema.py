from datetime import datetime, timezone

import pandas as pd
import pytest
from pydantic import ValidationError

from engine.schema import Event, EventType, validate_frame


def test_valid_event_defaults():
    e = Event(org_id="college-a", user_id="u_1", timestamp="2026-12-18T09:03:00Z", event_type="gate_exit")
    assert e.event_type is EventType.GATE_EXIT
    assert e.outcome.value == "success"
    assert e.attributes == {}


def test_naive_timestamp_is_treated_as_utc():
    e = Event(org_id="o", user_id="u", timestamp=datetime(2026, 1, 1, 9, 0), event_type="logon")
    assert e.timestamp.tzinfo == timezone.utc


def test_unknown_event_type_is_rejected():
    with pytest.raises(ValidationError):
        Event(org_id="o", user_id="u", timestamp="2026-01-01T09:00:00Z", event_type="teleport")


def test_empty_user_id_is_rejected():
    with pytest.raises(ValidationError):
        Event(org_id="o", user_id="", timestamp="2026-01-01T09:00:00Z", event_type="logon")


def test_validate_frame_normalises():
    df = pd.DataFrame({"org_id": ["o"], "user_id": ["u"], "timestamp": ["2026-01-01 09:00:00"], "event_type": ["logon"]})
    out = validate_frame(df)
    assert list(out.columns)[:5] == ["org_id", "user_id", "timestamp", "event_type", "outcome"]
    assert out.loc[0, "outcome"] == "success"
    assert str(out["timestamp"].dt.tz) == "UTC"


def test_validate_frame_missing_column():
    with pytest.raises(ValueError):
        validate_frame(pd.DataFrame({"user_id": ["u"]}))


def test_validate_frame_unknown_type():
    df = pd.DataFrame({"org_id": ["o"], "user_id": ["u"], "timestamp": ["2026-01-01"], "event_type": ["nope"]})
    with pytest.raises(ValueError):
        validate_frame(df)
