"""Writes a small, made-up activity export for trying the dashboard's upload page.

The file is deliberately "foreign": its columns are called who / when / action / result / ip, its dates are day/month/year,
and its action words are not ours. So the upload page has to be told what is what, the way it would be for a real client.
Two rows are broken on purpose (an unreadable date and a missing user), so you can see the refused-rows file.

Nothing here is real data: 30 invented people (emp001 to emp030), weekdays only, 25 days in March 2026.

    python scripts/phase7/make_demo_csv.py            -> data/synthetic/dashboard_demo_upload.csv
"""
import datetime as dt
import os
import random

OUT = os.path.join("data", "synthetic", "dashboard_demo_upload.csv")


def main() -> None:
    random.seed(3)
    actions = ["view-doc", "edit-doc", "download-doc", "send-mail"]
    rows = ["who,when,action,result,ip"]
    first_day = dt.date(2026, 3, 2)
    for person in range(1, 31):
        for offset in range(25):
            day = first_day + dt.timedelta(days=offset)
            if day.weekday() >= 5:
                continue
            for k in range(random.randint(4, 12)):
                hour, minute = random.randint(8, 18), random.randint(0, 59)
                word = "sign-in" if k == 0 else random.choice(actions)
                rows.append(f"emp{person:03d},{day.day:02d}/{day.month:02d}/{day.year} {hour:02d}:{minute:02d},{word},ok,10.0.0.{person}")
    rows.append("emp001,not-a-date,sign-in,ok,10.0.0.1")
    rows.append(",05/03/2026 10:00,sign-in,ok,10.0.0.1")
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", newline="\n") as fh:
        fh.write("\n".join(rows) + "\n")
    print(f"Wrote {OUT}: {len(rows) - 1} rows (2 of them broken on purpose).")


if __name__ == "__main__":
    main()
