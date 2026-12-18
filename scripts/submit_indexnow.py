#!/usr/bin/env python3
"""Submit new/changed pages to IndexNow after a GitHub Pages deploy.

Fails loudly (non-zero exit) if the submission is not accepted, so a green deploy run
really means search engines were notified. Never prints the key.
"""
import datetime as dt
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOST = os.getenv("SITE_HOST", "preventloss.org")
BASE = f"https://{HOST}"
ENDPOINT = os.getenv("INDEXNOW_ENDPOINT", "https://api.indexnow.org/indexnow")
HUBS = [BASE + "/", BASE + "/articles/"]  # always resubmitted: they list the newest articles
RECENT_DAYS = 2


def url_for(path):
    """Map a repository file path to its public URL (None for files that are not pages)."""
    path = path.strip().lstrip("/")
    if path == "index.html":
        return BASE + "/"
    if path.endswith("/index.html"):
        return BASE + "/" + path[: -len("index.html")]
    if path.endswith(".html"):
        return BASE + "/" + path
    return None


def changed_files(before):
    """HTML files changed by this deploy (push range if available, otherwise the last commit)."""
    ranges = []
    if before and set(before) != {"0"}:
        ranges.append([before, "HEAD"])
    ranges.append(["HEAD~1", "HEAD"])
    for a, b in ranges:
        r = subprocess.run(["git", "diff", "--name-only", a, b], cwd=ROOT, capture_output=True, text=True)
        if r.returncode == 0:
            return [line for line in r.stdout.splitlines() if line.strip()]
    return []


def recent_sitemap_urls(sitemap_text, today=None, days=RECENT_DAYS):
    """URLs whose <lastmod> is within the last few days (safety net if the git diff is unavailable)."""
    today = today or dt.datetime.now(dt.timezone.utc).date()
    cutoff = today - dt.timedelta(days=days)
    urls = []
    for loc, lastmod in re.findall(r"<loc>([^<]+)</loc>\s*<lastmod>([^<]+)</lastmod>", sitemap_text):
        try:
            if dt.date.fromisoformat(lastmod.strip()[:10]) >= cutoff:
                urls.append(loc.strip())
        except ValueError:
            continue
    return urls


def build_url_list(files, sitemap_text, today=None):
    urls = list(HUBS)
    urls += [u for u in (url_for(f) for f in files) if u]
    urls += [u for u in recent_sitemap_urls(sitemap_text, today) if u.startswith(BASE + "/")]
    return list(dict.fromkeys(urls))  # de-duplicate, keep order


def wait_for_key_file(key, attempts=10, delay=30):
    """The key file must be publicly reachable before IndexNow will accept the submission."""
    url = f"{BASE}/{key}.txt"
    for i in range(1, attempts + 1):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"Cache-Control": "no-cache"}), timeout=30) as r:
                if r.read().decode("utf-8", "replace").strip() == key:
                    return True
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            pass
        print(f"IndexNow key file not live yet (check {i}/{attempts}); waiting {delay}s...", flush=True)
        time.sleep(delay)
    return False


def submit(key, urls):
    body = json.dumps({"host": HOST, "key": key, "keyLocation": f"{BASE}/{key}.txt", "urlList": urls}).encode()
    for attempt in range(1, 4):
        req = urllib.request.Request(ENDPOINT, data=body, headers={"Content-Type": "application/json; charset=utf-8"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and attempt < 3:
                time.sleep(15 * attempt)
                continue
            return e.code
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            if attempt == 3:
                print(f"::error title=IndexNow::network error: {e}")
                return 0
            time.sleep(15 * attempt)
    return 0


def summary(lines):
    target = os.getenv("GITHUB_STEP_SUMMARY")
    if target:
        with open(target, "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")


def main():
    key = os.getenv("INDEXNOW_KEY", "").strip()
    if not key:
        print("::error title=IndexNow::INDEXNOW_KEY secret is missing or empty.")
        return 1
    files = changed_files(os.getenv("BEFORE_SHA", ""))
    sitemap = (ROOT / "sitemap.xml").read_text(encoding="utf-8") if (ROOT / "sitemap.xml").exists() else ""
    urls = build_url_list(files, sitemap)
    print(f"Submitting {len(urls)} URL(s) to IndexNow:")
    for u in urls:
        print("  " + u)
    if not wait_for_key_file(key):
        print(f"::error title=IndexNow::The key file is not reachable at {BASE}/<key>.txt after waiting. Check the deploy and the INDEXNOW_KEY secret.")
        return 1
    status = submit(key, urls)
    ok = status in (200, 202)
    print(f"IndexNow response: HTTP {status} ({'accepted' if ok else 'REJECTED'})")
    summary(["### IndexNow", f"- Response: HTTP {status} ({'accepted' if ok else 'rejected'})", f"- URLs submitted: {len(urls)}"] + [f"  - {u}" for u in urls[:30]])
    if not ok:
        print(f"::error title=IndexNow::Submission was not accepted (HTTP {status}). 403 = key/key file mismatch, 422 = URL host mismatch, 429 = rate limited.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
