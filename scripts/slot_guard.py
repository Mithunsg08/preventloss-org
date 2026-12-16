#!/usr/bin/env python3
"""Decide whether a scheduled/timer trigger should publish, or skip because its time slot is already done.

Publishing slots (UTC): 00:30 (6:00 AM IST), 09:00 (2:30 PM IST) and 15:00 (8:30 PM IST). A trigger belongs to the
latest slot that has started. It skips only if an article was already published since that slot began (backup
triggers and delayed runs), so an extra or late article in one slot never blocks the next slot.
Writes skip=true|false to $GITHUB_OUTPUT.
"""
import datetime as dt
import os
import subprocess
import sys

SLOTS_UTC = [(0, 30), (9, 0), (15, 0)]
GRACE_SECONDS = 300  # a publish a few minutes before the slot start still counts for it


def slot_start(now):
    """Start (aware UTC datetime) of the latest slot that is <= now."""
    candidates = []
    for day in (now.date() - dt.timedelta(days=1), now.date()):
        for h, m in SLOTS_UTC:
            candidates.append(dt.datetime(day.year, day.month, day.day, h, m, tzinfo=dt.timezone.utc))
    return max(c for c in candidates if c <= now)


def already_published(commit_times, now, grace=GRACE_SECONDS):
    start = slot_start(now).timestamp() - grace
    return any(t >= start for t in commit_times)


def publish_commit_times():
    out = subprocess.run(["git", "log", "--since=2 days ago", "--grep=^Publish daily editorial article", "--format=%ct"],
                         capture_output=True, text=True, check=True).stdout
    return [int(x) for x in out.split()]


def main():
    now = dt.datetime.now(dt.timezone.utc)
    skip = already_published(publish_commit_times(), now)
    print(f"Slot started {slot_start(now):%Y-%m-%d %H:%M} UTC; "
          + ("already published for this slot - skipping." if skip else "nothing published for this slot yet - publishing."))
    target = os.getenv("GITHUB_OUTPUT")
    if target:
        with open(target, "a", encoding="utf-8") as f:
            f.write(f"skip={'true' if skip else 'false'}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
