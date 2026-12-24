"""The feature catalogue: one place that names every daily feature, its group and its meaning.

The group is what the dashboard will later show as the "contributing factor" family
(for example "After-hours activity" or "New websites"). Keep names stable: Phase 3 to 9 refer to them.
"""
from __future__ import annotations

# Working day, in the event time zone (CERT: local time stored as UTC). Anything outside this window,
# and every Saturday or Sunday, counts as "off hours". Change here, rebuild features, nothing else needs touching.
WORK_START_HOUR = 7
WORK_END_HOUR = 19

# Heuristic site categories (domain or any sub-domain). They give explainable factors such as
# "visited job sites 6 times, normally 0". They are a documented heuristic, not a ground truth.
JOB_SITES = ["monster.com", "careerbuilder.com", "indeed.com", "simplyhired.com", "jobhuntersbible.com",
             "job-hunt.org", "hotjobs.yahoo.com", "linkedin.com", "glassdoor.com", "craigslist.org",
             "dice.com"]
CLOUD_STORAGE = ["dropbox.com", "box.com", "box.net", "drive.google.com", "docs.google.com", "onedrive.live.com",
                 "mediafire.com", "megaupload.com", "rapidshare.com", "4shared.com", "sendspace.com",
                 "wetransfer.com", "yousendit.com", "zshare.net", "sugarsync.com", "icloud.com"]
LEAK_SITES = ["wikileaks.org", "cableleaks.org", "leakdirectory.org", "openleaks.org", "pastebin.com",
              "anonymouse.org", "hidemyass.com"]
RISKY_EXTENSIONS = ["exe", "dll", "bat", "cmd", "msi", "scr", "zip", "rar", "7z", "tar", "gz", "iso", "jar"]

# (name, group, kind, description). kind: "count", "ratio", "hour", "size"
FEATURES = [
    # --- calendar context (not behaviour, but the models need it)
    ("dow", "Calendar", "context", "Day of week, Monday = 0"),
    ("is_weekend", "Calendar", "context", "1 on Saturday or Sunday"),
    ("user_day_index", "Calendar", "context", "Days since the user's first event (small = still warming up)"),
    ("active", "Calendar", "context", "1 if the user had any event that day"),
    # --- logon behaviour
    ("logon_count", "Logon", "count", "Number of logons"),
    ("logoff_count", "Logon", "count", "Number of logoffs"),
    ("first_logon_hour", "Logon", "hour", "Hour of the first logon (e.g. 8.5 = 08:30); empty if none"),
    ("last_logoff_hour", "Logon", "hour", "Hour of the last logoff; empty if none"),
    ("active_span_hours", "Logon", "hour", "Hours between the first and the last event of the day"),
    ("offhours_logon_count", "Logon", "count", "Logons outside working hours or at the weekend"),
    ("failed_logon_count", "Logon", "count", "Failed logons (CERT has none; the college data does)"),
    ("n_pcs", "Devices", "count", "Distinct PCs used"),
    ("n_new_pcs", "Devices", "count", "PCs used for the first time ever by this user"),
    # --- removable media
    ("device_connect_count", "Removable media", "count", "USB / removable device connects"),
    ("offhours_device_connect", "Removable media", "count", "Device connects outside working hours or at the weekend"),
    # --- files
    ("file_copy_count", "File copying", "count", "File copy events"),
    ("offhours_file_copy", "File copying", "count", "File copies outside working hours or at the weekend"),
    ("file_unique_ext", "File copying", "count", "Distinct file types copied"),
    ("file_risky_ext_count", "File copying", "count", "Copies of executables or archives (exe, zip, rar ...)"),
    # --- e-mail
    ("email_count", "E-mail", "count", "E-mails sent"),
    ("offhours_email", "E-mail", "count", "E-mails sent outside working hours or at the weekend"),
    ("email_external_count", "E-mail", "count", "E-mails with at least one recipient outside the company"),
    ("email_recipients_total", "E-mail", "count", "Recipients across all e-mails sent"),
    ("email_external_recipients", "E-mail", "count", "Recipients outside the company"),
    ("email_size_mb", "E-mail", "size", "Total size of e-mails sent, in MB"),
    ("email_attachment_count", "E-mail", "count", "Attachments sent"),
    # --- web
    ("web_count", "Web", "count", "Web visits"),
    ("offhours_web", "Web", "count", "Web visits outside working hours or at the weekend"),
    ("web_unique_domains", "Web", "count", "Distinct websites visited"),
    ("web_new_domains", "New websites", "count", "Websites visited for the first time ever by this user"),
    ("web_job_site_count", "Job sites", "count", "Visits to job-search sites"),
    ("web_cloud_storage_count", "Cloud storage", "count", "Visits to file-sharing or cloud-storage sites"),
    ("web_leak_site_count", "Leak sites", "count", "Visits to leak or anonymiser sites"),
    # --- overall
    ("total_events", "Overall", "count", "All events of the day"),
    ("offhours_event_share", "Overall", "ratio", "Share of the day's events that happened off hours (0 to 1)"),
]

FEATURE_NAMES = [f[0] for f in FEATURES]
BEHAVIOUR_FEATURES = [f[0] for f in FEATURES if f[2] != "context"]
FEATURE_GROUP = {f[0]: f[1] for f in FEATURES}
HOUR_FEATURES = [f[0] for f in FEATURES if f[2] == "hour"]
ID_COLUMNS = ["org_id", "user_id", "date", "group"]
LABEL_COLUMNS = ["org_id", "user_id", "date", "is_insider", "in_window"]


def domain_regex(domains) -> str:
    """Regex that matches a domain or any of its sub-domains."""
    body = "|".join(d.replace(".", r"\.") for d in domains)
    return rf"(?:^|\.)(?:{body})$"
