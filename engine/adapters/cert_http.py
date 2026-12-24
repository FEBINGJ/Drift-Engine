"""Stream the huge CERT http.csv (about 14 GB once unpacked) without ever saving it.

http.csv stays inside r4.2.tar.bz2. We read the archive as a stream, keep only the chosen users,
turn each visit into a `web_visit` event (domain only, never the page text or the full URL),
and stop reading the archive as soon as http.csv has been processed.

The archive is a multi-stream bz2, so it is opened with bz2.BZ2File (tarfile's own "r|bz2" mode
stops after the first stream).
"""
from __future__ import annotations

import bz2
import os
import tarfile
import time
from typing import Dict, Iterator, Optional

import pandas as pd

from engine.adapters.cert_adapter import COLUMNS, CertFormatError, _norm, check_columns, convert_chunk
from engine.schema.event import EVENT_COLUMNS


def _read_chunks(fileobj, chunksize: int, where: str) -> Iterator[pd.DataFrame]:
    spec = COLUMNS["http"]
    wanted = spec["required"] | spec["optional"]
    reader = pd.read_csv(
        fileobj,
        usecols=lambda c: _norm(c) in wanted,  # `content` (the page text) is never loaded
        dtype=str,
        chunksize=chunksize,
        on_bad_lines="warn",
        encoding_errors="replace",
    )
    first = True
    for chunk in reader:
        if first:
            check_columns(list(chunk.columns), "http", where)
            first = False
        chunk.columns = [_norm(c) for c in chunk.columns]
        yield chunk


def iter_http_events(source: str, user_org: Dict[str, str], chunksize: int = 500_000,
                     limit_chunks: Optional[int] = None, stats: Optional[dict] = None,
                     progress: bool = False) -> Iterator[pd.DataFrame]:
    """Yield `web_visit` events for the users in user_org.

    source: path to r4.2.tar.bz2 (streamed) or to an already extracted http.csv.
    limit_chunks: stop after this many chunks (a quick trial run on the first rows).
    stats: optional dict that is filled with rows_read / events / chunks / seconds.
    """
    st = stats if stats is not None else {}
    st.update(rows_read=0, events=0, chunks=0, seconds=0.0)
    t0 = time.time()

    def run(fileobj, where):
        for chunk in _read_chunks(fileobj, chunksize, where):
            st["chunks"] += 1
            st["rows_read"] += len(chunk)
            out = convert_chunk(chunk, "http", user_org)
            st["events"] += len(out)
            st["seconds"] = time.time() - t0
            if progress:
                print(f"  chunk {st['chunks']}: {st['rows_read']:,} rows read, {st['events']:,} events kept, "
                      f"{st['seconds'] / 60:.1f} min", flush=True)
            if len(out):
                yield out
            if limit_chunks and st["chunks"] >= limit_chunks:
                return

    low = source.lower()
    if low.endswith((".tar.bz2", ".tbz2", ".tbz")):
        found = False
        with bz2.BZ2File(source, "rb") as stream, tarfile.open(fileobj=stream, mode="r|") as tar:
            for m in tar:
                if m.isfile() and os.path.basename(m.name).lower() == "http.csv":
                    found = True
                    f = tar.extractfile(m)
                    yield from run(f, f"{os.path.basename(source)}:http.csv")
                    break  # nothing we need comes after http.csv
        if not found:
            raise CertFormatError(f"http.csv not found inside {source}")
    else:
        with open(source, "rb") as f:
            yield from run(f, os.path.basename(source))
    st["seconds"] = time.time() - t0


def empty_events() -> pd.DataFrame:
    return pd.DataFrame(columns=EVENT_COLUMNS)
