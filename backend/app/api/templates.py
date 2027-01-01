"""Sample files and the format guide, public on purpose: a client can look at them before they have an account.
They contain invented data only."""
from __future__ import annotations

import csv
import io
from typing import Dict

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

from backend.app.services.mapping import EVENT_TYPES

router = APIRouter(prefix="/templates", tags=["templates"])

WORKSPACE_ROWS = [
    ["user_id", "timestamp", "event_type", "outcome", "ip_address", "location", "attributes"],
    ["u0001", "2026-03-02T09:02:11Z", "logon", "success", "10.0.1.5", "IN", '{"login_type":"password"}'],
    ["u0001", "2026-03-02T09:20:40Z", "drive_view", "success", "10.0.1.5", "IN", '{"doc_hash":"d17","external":false}'],
    ["u0001", "2026-03-02T09:41:03Z", "drive_edit", "success", "10.0.1.5", "IN", '{"doc_hash":"d17","external":false}'],
    ["u0002", "2026-03-02T09:05:55Z", "logon", "success", "10.0.2.9", "IN", '{"login_type":"password"}'],
    ["u0002", "2026-03-02T11:12:09Z", "drive_download", "success", "10.0.2.9", "IN", '{"doc_hash":"d52","external":false}'],
    ["u0002", "2026-03-02T23:48:30Z", "failed_logon", "failure", "203.0.113.7", "XX", ""],
]
CERT_ROWS = [
    ["user_id", "timestamp", "event_type", "outcome", "device_id", "attributes"],
    ["u0001", "2026-03-02 09:02:11", "logon", "success", "PC-1042", ""],
    ["u0001", "2026-03-02 09:31:00", "email_send", "success", "PC-1042", '{"attachments":1,"recipients":2}'],
    ["u0001", "2026-03-02 13:10:22", "device_connect", "success", "PC-1042", ""],
    ["u0001", "2026-03-02 13:12:47", "file_copy", "success", "PC-1042", '{"extension":"xlsx"}'],
    ["u0002", "2026-03-02 08:55:03", "logon", "success", "PC-2210", ""],
    ["u0002", "2026-03-02 17:44:19", "logoff", "success", "PC-2210", ""],
]
USERS_ROWS = [
    ["user_id", "role", "department", "group", "email"],
    ["u0001", "analyst", "finance", "finance-analysts", "u0001@example.org"],
    ["u0002", "engineer", "it", "it-engineers", ""],
]
PROFILES: Dict[str, dict] = {
    "workspace": {"description": "Sign-ins, IP addresses, countries and Drive activity (Google Workspace style).", "rows": WORKSPACE_ROWS},
    "cert": {"description": "Company activity: logons, USB devices, file copies, e-mail and web use.", "rows": CERT_ROWS},
    "users": {"description": "Optional: who the users are (role, department, peer group, e-mail). Not events.", "rows": USERS_ROWS},
}


def _csv(rows) -> str:
    buf = io.StringIO()
    csv.writer(buf, lineterminator="\n").writerows(rows)
    return buf.getvalue()


@router.get("")
def list_templates() -> dict:
    """The fields we read, the event types we know, and the sample files you can download."""
    return {
        "required_columns": ["user_id", "timestamp", "event_type"],
        "optional_columns": ["outcome", "device_id", "ip_address", "location", "attributes"],
        "event_types": EVENT_TYPES,
        "timestamps": "ISO 8601, for example 2026-03-02T09:02:11Z, 2026-03-02 09:02:11 or 2026-03-02T14:32:11+05:30. "
                      "Times without an offset are read in your time zone. Another layout needs a date_format.",
        "never_send": "File names, document titles, e-mail subjects or bodies, messages, page URLs. Columns that are not "
                      "event fields are ignored and never stored.",
        "samples": {name: {"description": p["description"], "url": f"/templates/{name}.csv"} for name, p in PROFILES.items()},
        "guide": "docs/upload-format-guide.md",
    }


@router.get("/{name}.csv")
def sample_file(name: str) -> Response:
    p = PROFILES.get(name)
    if p is None:
        raise HTTPException(404, f"No sample called '{name}'. Available: {sorted(PROFILES)}")
    return Response(_csv(p["rows"]), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="drift-sample-{name}.csv"'})
