"""The Google Workspace feature list (Phase 3.5). Same shape as engine/features/catalog.py: (name, group, kind, description).

The group is the "contributing factor" family shown to the admin. Several features of one family are reduced to the
largest one by the scoring, so overlapping counters (for example downloads and off-hours downloads) do not count twice.

Everything is computed from events that carry metadata only: no document titles, no content, no e-mail addresses.
"""
from __future__ import annotations

# kinds: count, hour, ratio, context as in the CERT catalogue, plus "rare" (a count that is normally zero and meaningful
# the first time it is not; see engine/baseline/profile.py FLOOR_VAR).
# Hour of day and "off hours" are read in the ORGANISATION's time zone (builder argument `tz`), not in UTC.
# Anything before WORK_START_HOUR, from WORK_END_HOUR on, and every Saturday or Sunday is off hours.

WORKSPACE_FEATURES = [
    # --- calendar context (not behaviour, but the models need it)
    ("dow", "Calendar", "context", "Day of week in the organisation's time zone, Monday = 0"),
    ("is_weekend", "Calendar", "context", "1 on Saturday or Sunday"),
    ("user_day_index", "Calendar", "context", "Days since the user's first event (small = still warming up)"),
    ("active", "Calendar", "context", "1 if the user had any event that day"),
    # --- sign-ins
    ("logon_count", "Sign-ins", "count", "Successful sign-ins"),
    ("failed_logon_count", "Sign-ins", "count", "Failed sign-in attempts (a password-guessing burst shows up here)"),
    ("offhours_logon_count", "Sign-ins", "count", "Successful sign-ins outside working hours or at the weekend"),
    ("first_logon_hour", "Sign-ins", "hour", "Hour of the first successful sign-in (e.g. 8.5 = 08:30); empty if none"),
    ("last_activity_hour", "Sign-ins", "hour", "Hour of the last event of the day"),
    ("active_span_hours", "Sign-ins", "hour", "Hours between the first and the last event of the day"),
    ("suspicious_login_count", "Google risk signals", "rare",
     "Sign-ins that Google itself marked suspicious, or blocked as suspicious"),
    # --- where from
    ("n_ips", "Network locations", "count", "Distinct IP addresses used"),
    ("n_new_ips", "Network locations", "count", "IP addresses used for the first time ever by this user"),
    ("n_countries", "Network locations", "count", "Distinct countries (needs a GeoIP lookup; 0 without one)"),
    ("n_new_countries", "Network locations", "rare", "Countries used for the first time ever by this user"),
    # --- Drive
    ("drive_view_count", "Drive viewing", "count", "Documents viewed"),
    ("drive_unique_docs", "Drive viewing", "count", "Distinct documents touched (viewed, downloaded, edited, copied, shared, deleted)"),
    ("drive_new_docs", "New documents", "count", "Documents touched for the first time ever by this user"),
    ("drive_download_count", "Drive downloads", "count", "Documents downloaded"),
    ("offhours_drive_download", "Drive downloads", "count", "Downloads outside working hours or at the weekend"),
    ("drive_peak_hour_downloads", "Drive downloads", "count", "Most downloads inside a single clock hour of the day"),
    ("drive_edit_count", "Drive editing", "count", "Documents edited"),
    ("drive_delete_count", "Drive deletion", "count", "Documents deleted or moved to the bin"),
    ("drive_copy_count", "Drive copying", "count", "Documents copied"),
    ("drive_share_count", "Drive sharing", "count", "Sharing changes that give someone access"),
    ("drive_external_share_count", "Drive sharing", "count",
     "Sharing changes to someone outside the organisation, or to anyone with the link"),
    # --- third-party apps
    ("oauth_grant_count", "Third-party apps", "count", "Third-party apps the user granted access to their account"),
    ("oauth_new_apps", "Third-party apps", "rare", "Apps granted access for the first time ever by this user"),
    ("oauth_sensitive_grant_count", "Third-party apps", "rare", "Grants whose scope covers all of Drive or Gmail"),
    # --- overall
    ("total_events", "Overall", "count", "All events of the day"),
    ("offhours_event_share", "Overall", "ratio", "Share of the day's events that happened off hours (0 to 1)"),
]
