"""Write and read processed events (gzip-compressed csv, `attributes` stored as a JSON string)."""
from __future__ import annotations

import os
from typing import Iterable

import pandas as pd

from engine.schema.event import EVENT_COLUMNS, validate_frame


def write_events(chunks: Iterable[pd.DataFrame], path: str) -> int:
    """Write event chunks to path (.csv.gz). Returns the number of events written.

    Writes to path + ".part" first and renames at the end, so a crash never leaves a half file.
    An empty input still produces a valid file with just the header.
    """
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".part"
    n, first = 0, True
    for chunk in chunks:
        chunk = chunk[EVENT_COLUMNS]
        chunk.to_csv(tmp, mode="w" if first else "a", header=first, index=False,
                     compression={"method": "gzip", "compresslevel": 3})
        first = False
        n += len(chunk)
    if first:
        pd.DataFrame(columns=EVENT_COLUMNS).to_csv(tmp, index=False, compression={"method": "gzip", "compresslevel": 3})
    os.replace(tmp, path)
    return n


def read_events(path: str, validate: bool = True) -> pd.DataFrame:
    df = pd.read_csv(path, dtype={"user_id": str, "org_id": str, "device_id": str,
                                  "ip_address": str, "location": str, "attributes": str},
                     keep_default_na=False, na_values=[""])  # only an empty field is missing ("NA" is Namibia, not NaN)
    if validate:
        return validate_frame(df)
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True, format="ISO8601")
    return df
