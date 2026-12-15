#!/usr/bin/env python3
"""Idempotent site-wide SEO / GEO metadata pass.

Normalises the canonical host, robots/OG/Twitter/theme-color tags, descriptions and JSON-LD on every page.
Safe to re-run: each step checks for what is already there.   Usage: python scripts/seo_enhance.py
"""
import html
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://preventloss.org"
OLD_HOSTS = ("https://www.preventloss.org", "http://www.preventloss.org", "http://preventloss.org")
ROBOTS = "index, follow, max-image-preview:large, max-snippet:-1, max-video-preview:-1"
THEME = "#0f1117"
LOGO = BASE + "/assets/images/favicon.png"
CAT_SLUGS = {"loss prevention": "loss-prevention", "inventory management": "inventory-management", "procurement": "procurement",
             "internal audit": "internal-audit", "cost control": "cost-control", "operations excellence": "operations-excellence",
             "real case study": "real-case-study"}
LD = re.compile(r'(<script type="application/ld\+json">)(.*?)(</script>)', re.S)


CAT_NAMES = {v: k.title() for k, v in CAT_SLUGS.items()}


def listing_map(root=ROOT):
    """article file stem -> category slug, from the /articles/ page (the site's source of truth for categories)."""
    page = (root / "articles" / "index.html").read_text(encoding="utf-8")
    return {href.rsplit("/", 1)[-1][:-5]: cat.lower()
            for href, cat in re.findall(r'<a class="article-card[^"]*"\s+href="([^"]+)"\s+data-cat="([^"]+)"', page)}


def category_slug(name):
    n = (name or "").strip().lower()
    if "case" in n:
        return "real-case-study"
    return CAT_SLUGS.get(n)


def page_url(rel):
    if rel == "index.html":
        return BASE + "/"
    if rel.endswith("/index.html"):
        return BASE + "/" + rel[: -len("index.html")]
    return BASE + "/" + rel


def get_meta(s, name):
    m = re.search(r'<meta\s+(?:name|property)="' + re.escape(name) + r'"\s+content="([^"]*)"', s)
    return html.unescape(m.group(1)) if m else None


def set_meta(s, name, content):
    attr = "property" if name.startswith(("og:", "article:", "fb:")) else "name"
    tag = f'<meta {attr}="{name}" content="{html.escape(content, quote=True)}" />'
    pat = re.compile(r'<meta\s+(?:name|property)="' + re.escape(name) + r'"\s+content="[^"]*"\s*/?>')
    if pat.search(s):
        return pat.sub(lambda m: tag, s, count=1)
    return s.replace("</head>", "  " + tag + "\n</head>", 1)


def add_link(s, marker, tag):
    return s if marker in s else s.replace("</head>", "  " + tag + "\n</head>", 1)


def trim_description(text, limit=160):
    plain = html.unescape(text).strip()
    if len(plain) <= limit + 5:
        return text
    out = ""
    for sent in re.split(r"(?<=[.!?])\s+", plain):
        cand = (out + " " + sent).strip()
        if len(cand) <= limit - 2:
            out = cand
        else:
            break
    if len(out) < 90:  # first sentence alone is too long: cut at a word boundary
        out = plain[: limit - 2].rsplit(" ", 1)[0].rstrip(",;:—- ") + "…"
    return html.escape(out, quote=True)


def fix_title(s):
    m = re.search(r"<title>(.*?)</title>", s, re.S)
    if not m:
        return s
    raw = m.group(1)
    for suffix in (" | PreventLoss.org", " — PreventLoss.org"):
        plain = html.unescape(raw).strip()
        if len(plain) > 60 and plain.endswith(suffix) and len(plain) - len(suffix) >= 30:
            raw = raw.rstrip()[: -len(suffix)]
    return s[: m.start(1)] + raw + s[m.end(1):]


def flatten(data):
    """All schema nodes in a JSON-LD block (plain object, array, or @graph)."""
    if isinstance(data, list):
        return [n for x in data for n in flatten(x)]
    if isinstance(data, dict) and isinstance(data.get("@graph"), list):
        return [n for x in data["@graph"] for n in flatten(x)]
    return [data] if isinstance(data, dict) else []


def dump_ld(obj):
    return "\n" + json.dumps(obj, indent=2, ensure_ascii=False).replace("</", "<\\/") + "\n"


def publisher():
    return {"@type": "Organization", "name": "PreventLoss.org", "url": BASE, "logo": {"@type": "ImageObject", "url": LOGO, "width": 500, "height": 500}}


def breadcrumb(items):
    return {"@context": "https://schema.org", "@type": "BreadcrumbList",
            "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": n, "item": u} for i, (n, u) in enumerate(items)]}


def enrich_ld(s, rel, url, cat_name, og_image, hubs_exist):
    blocks = list(LD.finditer(s))
    types, out = [], s
    for m in reversed(blocks):
        try:
            data = json.loads(m.group(2))
        except ValueError:
            print(f"  ! invalid JSON-LD left untouched in {rel}")
            continue
        items = flatten(data)
        before = json.dumps(data, sort_keys=True)
        for it in items:
            if it.get("@type") == "Article":
                it.setdefault("image", [og_image])
                it["publisher"] = publisher()
                it.setdefault("inLanguage", "en-US")
                it.setdefault("isAccessibleForFree", True)
                if cat_name:
                    it.setdefault("articleSection", cat_name)
                it.setdefault("author", {"@type": "Organization", "name": "PreventLoss.org Editorial Team", "url": BASE + "/about.html"})
                it["mainEntityOfPage"] = {"@type": "WebPage", "@id": url}
                it.setdefault("dateModified", it.get("datePublished"))
        if json.dumps(data, sort_keys=True) != before:  # rewrite only blocks that actually changed
            out = out[: m.start(2)] + dump_ld(data) + out[m.end(2):]
    for m in blocks:
        try:
            d = json.loads(m.group(2))
            types += [x.get("@type") for x in flatten(d)]
        except ValueError:
            pass
    extra = []
    is_article = rel.startswith("articles/") and rel != "articles/index.html"
    if is_article and "Article" in types and "BreadcrumbList" not in types:
        headline = next((n.get("headline") for b in blocks for n in flatten(json.loads(b.group(2))) if n.get("headline")), None) or get_meta(s, "og:title") or ""
        crumbs = [("Home", BASE + "/"), ("Articles", BASE + "/articles/")]
        slug = category_slug(cat_name)
        if slug and hubs_exist:
            crumbs.append((cat_name, f"{BASE}/categories/{slug}.html"))
        crumbs.append((headline, url))
        extra.append(breadcrumb(crumbs))
    if rel == "index.html" and "Organization" not in types:
        extra.append({"@context": "https://schema.org", **publisher(), "description": get_meta(s, "description") or ""})
    for e in extra:
        out = out.replace("</head>", '  <script type="application/ld+json">' + dump_ld(e) + "</script>\n</head>", 1)
    return out


def enhance(rel, text, hubs_exist=True, listing=None):
    s = text
    for old in OLD_HOSTS:
        s = s.replace(old, BASE)
    s = s.replace(">www.preventloss.org<", ">preventloss.org<")
    url = page_url(rel)
    if re.search(r'<link\s+rel="canonical"', s):
        s = re.sub(r'<link\s+rel="canonical"\s+href="[^"]*"\s*/?>', f'<link rel="canonical" href="{url}" />', s, count=1)
    else:
        s = add_link(s, 'rel="canonical"', f'<link rel="canonical" href="{url}" />')
    if "noindex" not in (get_meta(s, "robots") or ""):
        s = set_meta(s, "robots", ROBOTS)
    d = re.search(r'<meta\s+name="description"\s+content="([^"]*)"', s)
    if d:
        s = s[: d.start(1)] + trim_description(d.group(1)) + s[d.end(1):]
    s = fix_title(s)
    is_article = rel.startswith("articles/") and rel != "articles/index.html"
    listing = listing if listing is not None else (listing_map() if is_article else {})
    stem = rel.rsplit("/", 1)[-1][:-5]
    slug = (listing.get(stem) or category_slug(get_meta(s, "article:section"))) if is_article else None
    cat_name = CAT_NAMES.get(slug) if slug else None
    slug = slug or "default"
    img = f"{BASE}/assets/images/og/{slug}.png"
    title = get_meta(s, "og:title") or html.unescape((re.search(r"<title>(.*?)</title>", s, re.S) or [None, ""])[1]).strip()
    desc = get_meta(s, "og:description") or get_meta(s, "description") or ""
    s = set_meta(s, "og:image", img)
    s = set_meta(s, "og:image:width", "1200")
    s = set_meta(s, "og:image:height", "630")
    s = set_meta(s, "og:image:alt", f"{title} — PreventLoss.org")
    s = set_meta(s, "og:locale", "en_US")
    if not get_meta(s, "og:url"):
        s = set_meta(s, "og:url", url)
    s = set_meta(s, "twitter:card", "summary_large_image")
    s = set_meta(s, "twitter:image", img)
    s = set_meta(s, "twitter:image:alt", f"{title} — PreventLoss.org")
    for k, v in (("twitter:title", title), ("twitter:description", desc)):
        if not get_meta(s, k):
            s = set_meta(s, k, v)
    s = set_meta(s, "theme-color", THEME)
    s = add_link(s, 'rel="icon"', '<link rel="icon" type="image/png" href="/assets/images/favicon.png" />')
    s = add_link(s, 'rel="apple-touch-icon"', '<link rel="apple-touch-icon" href="/assets/images/apple-touch-icon.png" />')
    s = add_link(s, 'type="application/rss+xml"', '<link rel="alternate" type="application/rss+xml" title="PreventLoss.org - Latest articles" href="/feed.xml" />')
    return enrich_ld(s, rel, url, cat_name, img, hubs_exist)


def site_pages():
    files = [p for p in ROOT.glob("*.html")] + list((ROOT / "articles").glob("*.html")) + list((ROOT / "categories").glob("*.html"))
    for p in sorted(files):
        t = p.read_text(encoding="utf-8")
        if p.name == "404.html" or 'http-equiv="refresh"' in t:
            continue
        yield p, p.relative_to(ROOT).as_posix(), t


def main():
    changed = 0
    listing = listing_map()
    for p, rel, t in site_pages():
        if rel.startswith("categories/"):
            continue  # generated by build_discovery.py with its own, complete metadata
        n = enhance(rel, t, hubs_exist=True, listing=listing)
        if n != t:
            p.write_text(n, encoding="utf-8")
            changed += 1
    print(f"SEO pass complete: {changed} page(s) updated.")


if __name__ == "__main__":
    sys.exit(main())
