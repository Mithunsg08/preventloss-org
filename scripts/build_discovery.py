#!/usr/bin/env python3
"""Generate the discovery files that help search engines and AI answer engines find every article.

  feed.xml              RSS 2.0 feed of the 30 newest articles
  llms.txt              concise site guide for LLM crawlers (llmstxt.org format)
  categories/<slug>.html  one static, crawlable hub page per category (with ItemList schema)
  sitemap.xml           hub URLs added / lastmod kept current

Reads everything from the repository's own pages, so it is deterministic and idempotent.
Usage: python scripts/build_discovery.py
"""
import datetime as dt
import html
import json
import re
import sys
from email.utils import format_datetime
from pathlib import Path
from xml.sax.saxutils import escape

sys.path.insert(0, str(Path(__file__).resolve().parent))
import seo_enhance as se  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
BASE = se.BASE
ART, CATS_DIR = ROOT / "articles", ROOT / "categories"
SITE_TITLE = "PreventLoss.org"
SITE_DESC = ("Free, practical guides for US businesses on loss prevention, inventory management, procurement, "
             "internal audit, cost control and operations excellence.")
CATEGORIES = [  # (slug, display name, hub description)
    ("loss-prevention", "Loss Prevention", "Loss prevention guides for retailers and operators: employee theft, shrinkage, fraud controls, investigations, cash handling and policies."),
    ("inventory-management", "Inventory Management", "Inventory management guides: cycle counts, record accuracy, valuation, safety stock, shrinkage and warehouse controls that keep stock records right."),
    ("procurement", "Procurement", "Procurement guides: purchasing controls, vendor fraud, three-way matching, supplier management and cost-saving practices for buyers."),
    ("internal-audit", "Internal Audit", "Internal audit guides: risk-based planning, control testing, fraud risk assessment, evidence, reporting and follow-up for operations teams."),
    ("cost-control", "Cost Control", "Cost control guides: budgeting, variance analysis, margin protection, cost to serve and practical ways to cut waste without hurting service."),
    ("operations-excellence", "Operations Excellence", "Operations excellence guides: SOPs, lean methods, KPIs, safety, continuous improvement and standard work for warehouses and stores."),
    ("real-case-study", "Real Case Study", "Case studies of fraud, shrink and process failures: how they were found, what caused them and the controls that fixed them."),
]
NAMES = {s: n for s, n, _ in CATEGORIES}
LD = se.LD


def meta(text, name):
    return se.get_meta(text, name)


def read_articles():
    """Every published article as a dict, newest first."""
    items = []
    listing = se.listing_map(ROOT)
    for p in sorted(ART.glob("*.html")):
        if p.name == "index.html":
            continue
        t = p.read_text(encoding="utf-8")
        if "application/ld+json" not in t and "og:title" not in t:
            continue
        title = meta(t, "og:title") or re.sub(r"\s*[|—]\s*PreventLoss\.org$", "", html.unescape((re.search(r"<title>(.*?)</title>", t, re.S) or [0, p.stem])[1]).strip())
        slug = listing.get(p.stem) or se.category_slug(meta(t, "article:section")) or ""
        date = (meta(t, "article:published_time") or "")[:10]
        if not date:
            m = re.search(r'"datePublished":\s*"(\d{4}-\d{2}-\d{2})', t)
            date = m.group(1) if m else "2026-06-01"
        items.append({"slug": p.stem, "url": f"{BASE}/articles/{p.name}", "title": title.strip(), "desc": (meta(t, "description") or "").strip(),
                      "cat": slug, "date": date})
    items.sort(key=lambda x: (x["date"], x["slug"]), reverse=True)
    return items


def listing_cards():
    """slug (lower) -> list of card HTML from /articles/ in page order (newest first)."""
    page = (ART / "index.html").read_text(encoding="utf-8")
    out = {}
    for m in re.finditer(r'<a class="article-card[^"]*"\s+href="[^"]+"\s+data-cat="([^"]+)".*?</a>', page, re.S):
        out.setdefault(m.group(1).lower(), []).append(m.group(0))
    return out


# ───────────────────────── feed.xml ─────────────────────────
def build_feed(items):
    latest = items[:30]
    last = dt.datetime.fromisoformat(latest[0]["date"] + "T00:00:00+00:00") if latest else dt.datetime(2026, 6, 1, tzinfo=dt.timezone.utc)
    rows = []
    for it in latest:
        when = dt.datetime.fromisoformat(it["date"] + "T00:00:00+00:00")
        cat = f"\n      <category>{escape(NAMES.get(it['cat'], ''))}</category>" if it["cat"] else ""
        rows.append(f"""    <item>
      <title>{escape(it['title'])}</title>
      <link>{it['url']}</link>
      <guid isPermaLink="true">{it['url']}</guid>
      <pubDate>{format_datetime(when)}</pubDate>{cat}
      <description>{escape(it['desc'])}</description>
    </item>""")
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">
  <channel>
    <title>{SITE_TITLE} - Latest articles</title>
    <link>{BASE}/</link>
    <description>{escape(SITE_DESC)}</description>
    <language>en-us</language>
    <lastBuildDate>{format_datetime(last)}</lastBuildDate>
    <atom:link href="{BASE}/feed.xml" rel="self" type="application/rss+xml" />
{chr(10).join(rows)}
  </channel>
</rss>
"""


# ───────────────────────── llms.txt ─────────────────────────
def build_llms(items):
    lines = [f"# {SITE_TITLE}", "", f"> {SITE_DESC} Articles are written for owners, managers, buyers, warehouse and audit teams.", "",
             "Every article names the primary sources it relies on, includes FAQs, and is free to read. "
             "Content is general guidance, not legal, tax or financial advice.", "", "## Start here", "",
             f"- [All articles]({BASE}/articles/): Searchable list of every guide",
             f"- [About]({BASE}/about.html): Who runs the site and why it exists",
             f"- [RSS feed]({BASE}/feed.xml): The 30 newest articles",
             f"- [Sitemap]({BASE}/sitemap.xml): Every indexable URL", ""]
    for slug, name, desc in CATEGORIES:
        mine = [i for i in items if i["cat"] == slug]
        if not mine:
            continue
        lines += [f"## {name}", "", f"- [{name} hub]({BASE}/categories/{slug}.html): {desc} ({len(mine)} articles)"]
        for i in mine[:12]:
            lines.append(f"- [{i['title']}]({i['url']}): {i['desc']}")
        lines.append("")
    lines += ["## Optional", "", f"- [Privacy policy]({BASE}/privacy.html)", f"- [Terms of use]({BASE}/terms.html)", ""]
    return "\n".join(lines)


# ───────────────────────── category hub pages ─────────────────────────
def hub_page(template, slug, name, desc, cards, items, counts, total):
    t = template
    title = f"{name} Guides & Articles | {SITE_TITLE}"
    url = f"{BASE}/categories/{slug}.html"
    img = f"{BASE}/assets/images/og/{slug}.png"
    t = re.sub(r"<title>.*?</title>", lambda m: f"<title>{html.escape(title, quote=False)}</title>", t, count=1, flags=re.S)
    for k, v in (("description", desc), ("og:title", f"{name} Guides & Articles"), ("og:description", desc), ("og:url", url),
                 ("og:image", img), ("og:image:alt", f"{name} — PreventLoss.org"), ("twitter:title", f"{name} Guides & Articles"),
                 ("twitter:description", desc), ("twitter:image", img), ("twitter:image:alt", f"{name} — PreventLoss.org"),
                 ("keywords", f"{name.lower()}, {name.lower()} guides, {name.lower()} articles, business guides")):
        t = se.set_meta(t, k, v)
    t = re.sub(r'<link rel="canonical" href="[^"]*" />', f'<link rel="canonical" href="{url}" />', t, count=1)
    # structured data: CollectionPage + ItemList, plus breadcrumbs
    mine = [i for i in items if i["cat"] == slug]
    coll = {"@context": "https://schema.org", "@type": "CollectionPage", "name": f"{name} Guides & Articles", "description": desc, "url": url,
            "inLanguage": "en-US", "isPartOf": {"@type": "WebSite", "name": SITE_TITLE, "url": BASE + "/"}, "publisher": se.publisher(),
            "mainEntity": {"@type": "ItemList", "numberOfItems": len(mine),
                           "itemListElement": [{"@type": "ListItem", "position": n + 1, "url": i["url"], "name": i["title"]} for n, i in enumerate(mine[:50])]}}
    crumbs = se.breadcrumb([("Home", BASE + "/"), ("Articles", BASE + "/articles/"), (name, url)])
    blocks = list(LD.finditer(t))
    if blocks:
        t = t[: blocks[0].start(2)] + se.dump_ld(coll) + t[blocks[0].end(2):]
    t = t.replace("</head>", '  <script type="application/ld+json">' + se.dump_ld(crumbs) + "</script>\n</head>", 1)
    # header
    t = re.sub(r"<h1>All Articles</h1>\s*<p>.*?</p>", f"<h1>{html.escape(name)} Articles &amp; Guides</h1>\n    <p>{html.escape(desc)}</p>", t, count=1, flags=re.S)
    # chip navigation replaces the search/filter bar (this page is a static, crawlable list)
    chips = [f'        <li><a class="cat-pill" href="/articles/" style="text-decoration:none">All articles <span class="pill-count">{total}</span></a></li>']
    for s2, n2, _ in CATEGORIES:
        active = " active" if s2 == slug else ""
        chips.append(f'        <li><a class="cat-pill{active}" data-cat="{s2 if s2 != "real-case-study" else "Real-case-study"}" href="/categories/{s2}.html" style="text-decoration:none">{n2} <span class="pill-count">{counts.get(s2, 0)}</span></a></li>')
    bar = ('<div class="filter-bar" role="navigation" aria-label="Browse categories">\n    <div class="filter-bar-inner">\n      <ul class="cat-pills">\n'
           + "\n".join(chips) + "\n      </ul>\n    </div>\n  </div>\n\n  ")
    t = re.sub(r'<div class="filter-bar".*?(?=<!-- ─── MAIN CONTENT)', lambda m: bar, t, count=1, flags=re.S)
    # article grid
    grid = '<div class="articles-grid" id="articles-grid" role="list">\n\n' + "\n\n".join(cards) + "\n\n    </div><!-- /articles-grid -->"
    t = re.sub(r'<div class="articles-grid" id="articles-grid" role="list">.*?</div><!-- /articles-grid -->', lambda m: grid, t, count=1, flags=re.S)
    t = re.sub(r"<script>\s*const grid .*?</script>\s*", "", t, count=1, flags=re.S)
    return t


def upsert_sitemap(text, loc, lastmod):
    pat = re.compile(r"(<loc>" + re.escape(loc) + r"</loc>\s*<lastmod>)[^<]*(</lastmod>)")
    if pat.search(text):
        return pat.sub(lambda m: m.group(1) + lastmod + m.group(2), text, count=1)
    entry = f"  <url>\n    <loc>{loc}</loc>\n    <lastmod>{lastmod}</lastmod>\n    <changefreq>daily</changefreq>\n    <priority>0.8</priority>\n  </url>\n\n"
    return text.replace("</urlset>", entry + "</urlset>", 1)


def build_all():
    """Write feed.xml, llms.txt, category hubs and sitemap entries. Returns the list of files written."""
    items = read_articles()
    cards = listing_cards()
    counts = {s: len(cards.get(s.lower(), [])) for s, _, _ in CATEGORIES}
    total = sum(counts.values())
    template = (ART / "index.html").read_text(encoding="utf-8")
    written = []

    def put(path, content):
        if not path.exists() or path.read_text(encoding="utf-8") != content:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
            written.append(path)

    put(ROOT / "feed.xml", build_feed(items))
    put(ROOT / "llms.txt", build_llms(items))
    sitemap = (ROOT / "sitemap.xml").read_text(encoding="utf-8")
    for slug, name, desc in CATEGORIES:
        mine = cards.get(slug.lower(), [])
        if not mine:
            continue
        newest = max((i["date"] for i in items if i["cat"] == slug), default=dt.date.today().isoformat())
        put(CATS_DIR / f"{slug}.html", hub_page(template, slug, name, desc, mine, items, counts, total))
        sitemap = upsert_sitemap(sitemap, f"{BASE}/categories/{slug}.html", newest)
    put(ROOT / "sitemap.xml", sitemap)
    home = (ROOT / "index.html").read_text(encoding="utf-8")
    put(ROOT / "index.html", re.sub(r'href="/articles/\?cat=([a-z-]+)"', lambda m: f'href="/categories/{m.group(1)}.html"', home))
    return written


if __name__ == "__main__":
    for path in build_all():
        print("wrote", path.relative_to(ROOT))
