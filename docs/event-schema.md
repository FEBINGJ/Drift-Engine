# Common event format (the contract)

Every client, whatever its platform, sends events in this one shape. The code is in `engine/schema/event.py`.

## Event

| Field | Type | Required | Notes |
|---|---|---|---|
| `org_id` | string | yes | Which organisation sent it |
| `user_id` | string | yes | Pseudonymous ID where possible. Never a name or e-mail |
| `timestamp` | datetime | yes | Stored in UTC. A naive timestamp is treated as UTC |
| `event_type` | enum | yes | See the list below |
| `outcome` | `success` or `failure` | no | Default `success` |
| `device_id` | string | no | Device or machine identifier |
| `ip_address` | string | no | |
| `location` | string | no | Gate, building, campus zone |
| `attributes` | object | no | Small non-content extras: counts, sizes, a category. **Never content** (no e-mail text, no page text, no file contents) |

## Event types

`logon`, `logoff`, `failed_logon`, `password_change`, `device_connect`, `device_disconnect`, `file_copy`,
`email_send`, `web_visit`, `attendance_marked`, `gate_entry`, `gate_exit`

Google Workspace (added in Phase 3.5): `drive_view`, `drive_download`, `drive_edit`, `drive_delete`, `drive_share`, `drive_copy`,
`oauth_grant`. Mapping, kept attributes and privacy rules: `docs/workspace-events.md`.

## User record (peer groups)

| Field | Notes |
|---|---|
| `org_id`, `user_id` | Same IDs as in events |
| `role` | Job role, or "student" |
| `department` | Department, or class/section for a college |
| `group` | Peer group used for comparison |

## Example

```json
{
  "org_id": "college-a",
  "user_id": "u_1042",
  "timestamp": "2026-12-18T09:03:00Z",
  "event_type": "gate_exit",
  "outcome": "success",
  "device_id": null,
  "location": "gate-2",
  "attributes": {}
}
```

## Mapping from CERT r4.2 (implemented in Phase 1: `engine/adapters/cert_adapter.py`)

| CERT file | Becomes | `attributes` kept |
|---|---|---|
| `logon.csv` | `logon` / `logoff` | none |
| `device.csv` | `device_connect` / `device_disconnect` | none |
| `file.csv` | `file_copy` | `ext` (file extension only; name and content dropped) |
| `email.csv` | `email_send` | `recipients`, `external` (recipients outside `dtaa.com`), `size`, `attachments` (count) |
| `http.csv` | `web_visit` | `domain` only (full URL and page text dropped) |
| `LDAP` files | user records | latest monthly snapshot per user: role, department; `group` = department |
| `psychometric.csv` | not used | |

Rules: the `content` columns are never read from disk. Names and e-mail addresses from LDAP are dropped.
CERT timestamps carry no time zone and are treated as UTC. `device_id` is the CERT `pc` column.
`outcome` is always `success`.

**Known gap:** CERT records no failed logons, so `failed_logon` and the failure-rate feature will only be
exercised by the simulated college data.

## Processed files (Phase 1 output)

`data/processed/cert/events_<source>.csv.gz` for logon, device, file, email, http. Columns are exactly the
event fields above in this order; `timestamp` is ISO 8601 UTC; `attributes` is a JSON string.
Read them with `engine.adapters.cert_io.read_events(path)`.

`data/processed/users.csv`: `org_id, user_id, role, department, group, is_insider, scenario, insider_start, insider_end`.
The insider columns are the ground truth, used only for evaluation, never as a model input.

## Mapping from Google Workspace

See `docs/workspace-events.md`. Login events map to `logon` / `failed_logon` / `logoff` / `password_change`, Drive activity to the
`drive_*` types and token grants to `oauth_grant`. `attributes` holds only a hashed document id, a document type, a visibility, an
external flag, an app name and similar. `location` holds a country code when a GeoIP lookup is available.

## Mapping from the simulated college (Org 2)

Student login to `logon`, attendance to `attendance_marked`, gate scans to `gate_entry` / `gate_exit`.
Injected anomalies: proxy attendance, odd-hour gate entry, one ID on two devices.
