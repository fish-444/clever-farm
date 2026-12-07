"""Makes web/lib/records/watering-table.json: inputs and the answers of the REAL watering.py (homefarm.C).

web/lib/records/watering.test.ts runs the TypeScript port on the same inputs and compares every value (D49).
Run again whenever watering.py changes (the test fails when the sha256 written here no longer matches):

    python scripts/make_watering_table.py <path to alocasia-farm>      (from web/)
"""
import hashlib
import itertools
import json
import os
import sys
from datetime import date, timedelta

app = os.path.abspath(sys.argv[1])
os.environ.pop("WATER_FALLBACK_DAYS", None)
os.environ.pop("WATER_DRY_DAYS", None)
os.environ["WATER_PROFILE"] = os.path.join(app, "no-such-profile.json")  # the default profile, as in the app today
sys.path.insert(0, app)
import watering  # noqa: E402

PROFILES = {
    "default": None,
    "test": {"source": "테스트 프로필", "base_interval_days": 6, "by_month": {"8": 3}},
    "padded": {"source": "두 자리 달", "base_interval_days": 4, "by_month": {"08": 2.5, "09": "7", "10": 0, "11": "x"}},
    "half": {"base_interval_days": 3.5, "by_month": {"1": 0.25, "2": 0.5, "3": 1.5, "4": 2.25, "5": 29.5, "6": 30.5}},
    "empty": {},
    "bad_base": {"source": "", "base_interval_days": "none", "by_month": None},
}
SOILS = ["건조", "일반", "과습", None, "모름"]


def logs(last: date):
    d = lambda n: (last - timedelta(days=n)).isoformat()  # noqa: E731
    return {
        "none": ([], None),
        "one": ([d(0)], d(0)),
        "several": ([d(15), d(11), d(6), d(0)], d(0)),
        "even_count": ([d(9), d(4), d(0)], d(0)),
        "same_day_twice": ([d(5), d(5), d(0), d(0)], d(0)),
        "long_gap": ([d(45), d(40), d(0)], d(0)),
        "broken": ([d(7), "어제", 20261205, "2026-02-30", None, d(0)], d(0)),
        "broken_last": ([d(3), d(0)], "not-a-date"),
        "unsorted": ([d(0), d(8), d(3)], d(0)),
    }


rows = []


def add(prof_name, soil, month, shapes, offsets):
    last = date(2026, month, 10)
    for shape, (log, last_w) in logs(last).items():
        if shape not in shapes:
            continue
        for off in offsets:  # before the due date, on it, after it
            today = last + timedelta(days=off)
            plant = {"soil": soil, "water_log": log, "last_watered": last_w}
            got = watering.recommend(dict(plant), today, PROFILES[prof_name])
            rows.append({"profile": prof_name, "plant": plant, "today": today.isoformat(), "expect": got})


ALL_SHAPES = list(logs(date(2026, 1, 10)))
for soil in SOILS:
    for month in range(1, 13):  # every record shape in three months, one shape in the others
        add("default", soil, month, ALL_SHAPES if month in (1, 7, 12) else ["one"], (0, 5, 8, 9, 40))
for prof_name in [n for n in PROFILES if n != "default"]:
    for soil, month in itertools.product(["일반", "건조", "과습"], range(1, 13)):
        add(prof_name, soil, month, ["one", "several"], (0, 9))

# month end, year end, leap day
for last in (date(2026, 1, 28), date(2026, 12, 27), date(2028, 2, 25), date(2027, 2, 25)):
    for soil in SOILS[:3]:
        plant = {"soil": soil, "water_log": [last.isoformat()], "last_watered": last.isoformat()}
        for off in (0, 4, 10):
            today = last + timedelta(days=off)
            rows.append({"profile": "default", "plant": plant, "today": today.isoformat(),
                         "expect": watering.recommend(dict(plant), today, None)})

upcoming = []
plants = [{"soil": s, "water_log": [d], "last_watered": d}
          for s, d in [("일반", "2026-12-01"), ("건조", "2026-12-01"), ("과습", "2026-11-25"), ("일반", "2026-12-28"),
                       ("일반", None), ("일반", "2026-11-01")]]
for month, today in itertools.product(["2026-11", "2026-12", "2027-01"], ["2026-11-30", "2026-12-05", "2026-12-09", "2026-12-31"]):
    upcoming.append({"plants": plants, "month": month, "today": today,
                     "expect": watering.upcoming([dict(p) for p in plants], month, date.fromisoformat(today), None)})

with open(os.path.join(app, "watering.py"), "rb") as f:
    sha = hashlib.sha256(f.read()).hexdigest()
out = {"source": "alocasia-farm/watering.py", "sha256": sha, "profiles": PROFILES, "recommend": rows, "upcoming": upcoming}
target = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lib", "records", "watering-table.json")
with open(target, "w", encoding="utf-8", newline="\n") as f:
    json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
print(len(rows), "recommend rows,", len(upcoming), "upcoming rows, sha256", sha[:12])
