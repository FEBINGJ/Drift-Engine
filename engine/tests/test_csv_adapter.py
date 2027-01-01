import io

import pandas as pd
import pytest

from engine.adapters.csv_adapter import CsvAdapter, CsvMappingError
from engine.schema import EVENT_COLUMNS


def read(text, **kw):
    a = CsvAdapter("org1", io.StringIO(text), **kw)
    return a.load_events(), a.report


def test_default_names_and_columns():
    df, rep = read("user_id,timestamp,event_type\nu1,2026-03-02T09:00:00Z,logon\n")
    assert list(df.columns) == EVENT_COLUMNS and df.loc[0, "org_id"] == "org1" and df.loc[0, "outcome"] == "success"
    assert rep.rows_read == 1 and rep.rows_dropped == 0 and rep.ignored_columns == []


def test_their_names_words_and_local_time():
    text = "emp,when,what,res,subject\ne1,2026-03-02 09:00,LOGIN,ok,secret\n"
    df, rep = read(text, column_map={"user_id": "emp", "timestamp": "when", "event_type": "what", "outcome": "res"},
                   event_type_map={"login": "logon"}, outcome_map={"OK": "success"}, tz="Asia/Kolkata")
    assert df.loc[0, "event_type"] == "logon" and df.loc[0, "outcome"] == "success"
    assert df.loc[0, "timestamp"] == pd.Timestamp("2026-03-02 03:30", tz="UTC")
    assert rep.ignored_columns == ["subject"]


def test_mixed_offsets_and_naive_in_one_column():
    text = "user_id,timestamp,event_type\nu,2026-03-02T09:00:00Z,logon\nu,2026-03-02T14:30:00+05:30,logon\nu,2026-03-02 09:00:00,logon\n"
    df, _ = read(text, tz="Asia/Kolkata")
    assert [t.isoformat() for t in df["timestamp"]] == ["2026-03-02T09:00:00+00:00", "2026-03-02T09:00:00+00:00", "2026-03-02T03:30:00+00:00"]


def test_bad_rows_are_dropped_and_counted_with_row_numbers():
    text = "user_id,timestamp,event_type\n,2026-03-02,logon\nu,not-a-date,logon\nu,2026-03-02,\nu,2026-03-02,logon\n"
    a = CsvAdapter("o", io.StringIO(text), keep_row_numbers=True)
    df = a.load_events()
    assert len(df) == 1 and df.loc[0, "source_row"] == 5            # line 5 of the file: header is line 1
    assert a.report.rows_read == 4 and a.report.rows_dropped == 3


def test_chunks_give_the_same_result_as_one_read():
    rows = "".join(f"u{i % 7},2026-03-02T09:{i % 60:02d}:00Z,logon\n" for i in range(500))
    text = "user_id,timestamp,event_type\n" + rows
    whole = CsvAdapter("o", io.StringIO(text), chunksize=10_000).load_events()
    parts = CsvAdapter("o", io.StringIO(text), chunksize=37).load_events()
    pd.testing.assert_frame_equal(whole, parts)


def test_mapping_errors_name_the_problem():
    with pytest.raises(CsvMappingError, match="required column"):
        read("a,b\n1,2\n")
    with pytest.raises(CsvMappingError, match="not event fields"):
        CsvAdapter("o", io.StringIO(""), column_map={"password": "pw"})
    with pytest.raises(CsvMappingError, match="not in the file"):
        read("user_id,timestamp,event_type\nu,2026-03-02,logon\n", column_map={"ip_address": "ip"})
    with pytest.raises(CsvMappingError, match="time zone"):
        CsvAdapter("o", io.StringIO(""), tz="Mars/Base")
    with pytest.raises(CsvMappingError, match="no header"):
        read("")


def test_no_user_records_from_an_event_file():
    assert CsvAdapter("o", io.StringIO("")).load_users().empty


def test_read_header_returns_trimmed_names_and_rewinds():
    import io
    from engine.adapters.csv_adapter import CsvAdapter, CsvMappingError
    import pytest
    src = io.BytesIO(b" user_id , When,Action\nu1,2026-03-02,logon\n")
    a = CsvAdapter("org", src)
    assert a.read_header() == ["user_id", "When", "Action"]
    assert src.tell() == 0
    with pytest.raises(CsvMappingError):
        CsvAdapter("org", io.BytesIO(b"")).read_header()
    with pytest.raises(CsvMappingError):
        CsvAdapter("org", io.BytesIO((",".join("c" for _ in range(500)) + "\n").encode())).read_header()
