# Google Workspace events and features (Phase 3.5)

How Google Workspace activity becomes the engine's common events, what is kept, what is thrown away, and which features
the engine computes. The adapter is `engine/adapters/workspace_adapter.py`, the features `engine/features/workspace_catalog.py`
and `workspace_builder.py`.

## 1. Where the data comes from

The Reports API (`activities.list`) returns activity records per application. This version reads three applications:
`login`, `drive` and `token`. Each record has this shape (field names from Google's reference):

```
id: time, uniqueQualifier, applicationName, customerId
actor: profileId, email, callerType
ipAddress, ownerDomain
events[]: type, name, parameters[]      (a parameter has name and one of value, boolValue, intValue, multiValue, ...)
```

Reports API delays (from Google's pages, checked 22 December 2026): login, admin, drive, gmail and meet events appear within
a couple of minutes; token events within a couple of hours. Records are kept 6 months. Phase 6b will poll for them.

## 2. Mapping to common events

| Google application, event name | Common event type | Attributes kept |
|---|---|---|
| login, `login_success` | `logon` | `login_type`, `suspicious` (1 if Google flagged it) |
| login, `login_failure` | `failed_logon` | `login_type` |
| login, `suspicious_login`, `suspicious_login_less_secure_app`, `suspicious_programmatic_login` | `failed_logon` | `suspicious` = 1 |
| login, `logout` | `logoff` | |
| login, `password_edit` | `password_change` | |
| drive, `view` / `download` / `edit` / `copy` | `drive_view` / `drive_download` / `drive_edit` / `drive_copy` | `doc_hash`, `doc_type`, `visibility` |
| drive, `delete` and `trash` | `drive_delete` | same, plus `kind` = trash for `trash` |
| drive, `change_user_access`, `change_document_visibility`, `change_document_access_scope`, `shared_drive_membership_change` | `drive_share` | `doc_hash`, `doc_type`, `visibility`, `external` (1 or 0) |
| token, `authorize` | `oauth_grant` | `app`, `sensitive` (1 if the scope covers all of Drive or Gmail, or admin) |

Everything else is counted in the adapter's `stats` and skipped: Drive create, upload, move, rename, preview, print; token
revoke and API activity; 2-step and recovery changes; all other applications (Gmail, Meet, Calendar, admin ...). Changes that
remove access or make a document private are not shares and are skipped.

"External" means: the share target is in a domain that is not the organisation's, or the document became reachable by "anyone with
the link" or "public on the web". If the organisation's domains are not configured, the record's `ownerDomain` is used.

## 3. What is kept and what is thrown away

| Read from Google | Stored in events |
|---|---|
| document title, owner e-mail, share-target e-mail | **never stored** |
| document id | replaced by `doc_hash`, a keyed hash (HMAC-SHA256, 16 hex characters) |
| user e-mail, name | **never stored in events**. User id is Google's numeric `profileId`; the e-mail goes only into the adapter's `identity_map`, which belongs in the backend database so the admin can see who to lock |
| IP address | `ip_address` (the event contract has this field) |
| country | `location`, filled by a GeoIP function you pass to the adapter; empty if none |

The hash key is `DRIFT_HASH_SECRET` (environment variable) or the `secret=` argument. **Keep it constant** for the life of an
organisation, or every document looks "new" again. Without either the adapter uses a development value and sets
`using_dev_secret`; the Phase 6b setup must refuse that.

## 4. Time zone

Events are UTC, as everywhere. The Workspace feature builder takes the organisation's time zone (`tz`, e.g. `Asia/Kolkata`; always pass it, the default UTC
shifts days and off hours for any other zone)
and reads the day, the hour and "off hours" there: before 07:00, from 19:00, or any Saturday or Sunday. A 23:00 download in India
is therefore a night download on that day, not a 17:30 one.

## 5. The features

27 behaviour features plus 4 calendar columns. "New ever" means first time in the data the engine has seen for that
user (after a 6-month backfill this is meaningful; in the first weeks everything is new, which the warm-up covers).
Kind `rare` is a count that is normally zero; it gets a smaller variance floor so that a single occurrence stands out.

| Feature | Family shown to the admin | Kind | Meaning |
|---|---|---|---|
| `logon_count` | Sign-ins | count | Successful sign-ins |
| `failed_logon_count` | Sign-ins | count | Failed sign-in attempts (a password-guessing burst shows up here) |
| `offhours_logon_count` | Sign-ins | count | Successful sign-ins outside working hours or at the weekend |
| `first_logon_hour` | Sign-ins | hour | Hour of the first successful sign-in (e.g. 8.5 = 08:30); empty if none |
| `last_activity_hour` | Sign-ins | hour | Hour of the last event of the day |
| `active_span_hours` | Sign-ins | hour | Hours between the first and the last event of the day |
| `suspicious_login_count` | Google risk signals | rare | Sign-ins that Google itself marked suspicious, or blocked as suspicious |
| `n_ips` | Network locations | count | Distinct IP addresses used |
| `n_new_ips` | Network locations | count | IP addresses used for the first time ever by this user |
| `n_countries` | Network locations | count | Distinct countries (needs a GeoIP lookup; 0 without one) |
| `n_new_countries` | Network locations | rare | Countries used for the first time ever by this user |
| `drive_view_count` | Drive viewing | count | Documents viewed |
| `drive_unique_docs` | Drive viewing | count | Distinct documents touched (viewed, downloaded, edited, copied, shared, deleted) |
| `drive_new_docs` | New documents | count | Documents touched for the first time ever by this user |
| `drive_download_count` | Drive downloads | count | Documents downloaded |
| `offhours_drive_download` | Drive downloads | count | Downloads outside working hours or at the weekend |
| `drive_peak_hour_downloads` | Drive downloads | count | Most downloads inside a single clock hour of the day |
| `drive_edit_count` | Drive editing | count | Documents edited |
| `drive_delete_count` | Drive deletion | count | Documents deleted or moved to the bin |
| `drive_copy_count` | Drive copying | count | Documents copied |
| `drive_share_count` | Drive sharing | count | Sharing changes that give someone access |
| `drive_external_share_count` | Drive sharing | count | Sharing changes to someone outside the organisation, or to anyone with the link |
| `oauth_grant_count` | Third-party apps | count | Third-party apps the user granted access to their account |
| `oauth_new_apps` | Third-party apps | rare | Apps granted access for the first time ever by this user |
| `oauth_sensitive_grant_count` | Third-party apps | rare | Grants whose scope covers all of Drive or Gmail |
| `total_events` | Overall | count | All events of the day |
| `offhours_event_share` | Overall | ratio | Share of the day's events that happened off hours (0 to 1) |

## 6. Not yet verified against a real domain

I could build and test everything above on simulated data and on Google's published documentation. These points need a check on a
real domain during Phase 6b week 1; the adapter is written to tolerate the likely variants:

1. `login_success` is the name used in Google's examples; it has no section of its own on their login page. If the live name
   differs, add it to `_login` in the adapter (one line).
2. `id.time` is documented as Unix seconds but shown as RFC 3339 in responses. The adapter accepts both.
3. The Directory API user `id` should equal the Reports API `actor.profileId`. If not, map by e-mail in the backend.
4. Exact parameters of `change_document_access_scope` and of the Google risk flag on `login_success` (`is_suspicious`), and
   whether `suspicious_login` records a blocked attempt (we count it as a failed sign-in) or an allowed one.
5. Which applications the Reports API returns for your Workspace edition.
6. GeoIP: no database is bundled. Until one is plugged in, `n_countries` and `n_new_countries` stay 0 and "new IP" does the job.
7. The read-only reports scope and the Directory scope for lock: confirm in the Phase 6b setup guide.
