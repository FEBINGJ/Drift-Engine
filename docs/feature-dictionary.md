# Feature dictionary (Phase 2)

One row per user per calendar day. The table is `data/processed/features/user_day_features.csv.gz`; the code is
`engine/features/builder.py`; the names and groups come from `engine/features/catalog.py` (the single source of truth).

## Rules

- **Off hours** = before 7:00, from 19:00 onwards, or any Saturday or Sunday. Change `WORK_START_HOUR` / `WORK_END_HOUR` in the catalogue and rebuild.
- **Dense calendar**: every day between a user's first and last event has a row. Days without activity are zeros and `active = 0`.
- **Empty hour values**: `first_logon_hour`, `last_logoff_hour` and `active_span_hours` are empty when there was nothing to measure. They are not zero.
- **"New" features** (`n_new_pcs`, `web_new_domains`) count things seen for the first time ever by that user. They are large in a user's first weeks, so Phase 3 ignores a warm-up period (see `user_day_index`).
- **Labels are not in this table.** `user_day_labels.csv.gz` holds `is_insider` and `in_window` for evaluation only.
- **Site categories** (job sites, cloud storage, leak sites) are a documented keyword heuristic, listed in the catalogue. They are meant to give readable alert reasons, not to be a ground truth.
- Risky file types: exe, dll, bat, cmd, msi, scr, zip, rar, 7z, tar, gz, iso, jar.

## Features

| Feature | Group | Kind | Meaning |
|---|---|---|---|
| `dow` | Calendar | context | Day of week, Monday = 0 |
| `is_weekend` | Calendar | context | 1 on Saturday or Sunday |
| `user_day_index` | Calendar | context | Days since the user's first event (small = still warming up) |
| `active` | Calendar | context | 1 if the user had any event that day |
| `logon_count` | Logon | count | Number of logons |
| `logoff_count` | Logon | count | Number of logoffs |
| `first_logon_hour` | Logon | hour | Hour of the first logon (e.g. 8.5 = 08:30); empty if none |
| `last_logoff_hour` | Logon | hour | Hour of the last logoff; empty if none |
| `active_span_hours` | Logon | hour | Hours between the first and the last event of the day |
| `offhours_logon_count` | Logon | count | Logons outside working hours or at the weekend |
| `failed_logon_count` | Logon | count | Failed logons (CERT has none; the college data does) |
| `n_pcs` | Devices | count | Distinct PCs used |
| `n_new_pcs` | Devices | count | PCs used for the first time ever by this user |
| `device_connect_count` | Removable media | count | USB / removable device connects |
| `offhours_device_connect` | Removable media | count | Device connects outside working hours or at the weekend |
| `file_copy_count` | File copying | count | File copy events |
| `offhours_file_copy` | File copying | count | File copies outside working hours or at the weekend |
| `file_unique_ext` | File copying | count | Distinct file types copied |
| `file_risky_ext_count` | File copying | count | Copies of executables or archives (exe, zip, rar ...) |
| `email_count` | E-mail | count | E-mails sent |
| `offhours_email` | E-mail | count | E-mails sent outside working hours or at the weekend |
| `email_external_count` | E-mail | count | E-mails with at least one recipient outside the company |
| `email_recipients_total` | E-mail | count | Recipients across all e-mails sent |
| `email_external_recipients` | E-mail | count | Recipients outside the company |
| `email_size_mb` | E-mail | size | Total size of e-mails sent, in MB |
| `email_attachment_count` | E-mail | count | Attachments sent |
| `web_count` | Web | count | Web visits |
| `offhours_web` | Web | count | Web visits outside working hours or at the weekend |
| `web_unique_domains` | Web | count | Distinct websites visited |
| `web_new_domains` | New websites | count | Websites visited for the first time ever by this user |
| `web_job_site_count` | Job sites | count | Visits to job-search sites |
| `web_cloud_storage_count` | Cloud storage | count | Visits to file-sharing or cloud-storage sites |
| `web_leak_site_count` | Leak sites | count | Visits to leak or anonymiser sites |
| `total_events` | Overall | count | All events of the day |
| `offhours_event_share` | Overall | ratio | Share of the day's events that happened off hours (0 to 1) |

The groups are what the dashboard will show as the "contributing factor" families in an alert.

## Identity columns

`org_id`, `user_id`, `date` (YYYY-MM-DD), `group` (peer group, the department for CERT).

## Known limits

- CERT has no failed logons, so `failed_logon_count` is always 0 on CERT. The simulated college (Phase 8) fills it.
- CERT times have no time zone; they are treated as UTC, so "off hours" means off hours in the company's own clock.
- Web features depend on `http` events. If step 4 of Phase 1 was skipped they are all zero.
