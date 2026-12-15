"""Pure helpers that keep the homepage and /articles/ page consistent after each publish.

All functions take page HTML and return new HTML (no file I/O), so they are easy to test.
"""
import html
import re
from collections import Counter

# Category -> slug used on the articles page (matches its filter pills and CSS exactly).
LIST_SLUG = {
    "Loss Prevention": "loss-prevention",
    "Inventory Management": "inventory-management",
    "Procurement": "procurement",
    "Internal Audit": "internal-audit",
    "Cost Control": "cost-control",
    "Operations Excellence": "operations-excellence",
    "Real Case Study": "Real-case-study",
}
# Category -> short code used by the homepage cards.
HOME_CODE = {
    "Loss Prevention": "lp", "Inventory Management": "im", "Procurement": "pr",
    "Internal Audit": "ia", "Cost Control": "cc", "Operations Excellence": "oe", "Real Case Study": "cs",
}
MAX_HOME = 10  # "Recent articles" on the homepage; the Featured guide section is never touched


def esc(value):
    return html.escape(str(value), quote=True)


# ───────────────────────── /articles/ page ─────────────────────────
def listing_card(slug, title, excerpt, category, date_label, minutes):
    return f'''      <a class="article-card"
         href="/articles/{slug}.html"
         data-cat="{LIST_SLUG[category]}"
         data-title="{esc(title)}"
         role="listitem">
        <div class="card-cat"><span class="dot"></span>{esc(category)}</div>
        <div class="card-title">{esc(title)}</div>
        <div class="card-excerpt">{esc(excerpt)}</div>
        <div class="card-meta">
          <div class="card-meta-left">
            <span class="card-meta-item">🗓 {esc(date_label)}</span>
            <span class="card-meta-item">⏱ {minutes} min read</span>
          </div>
          <span class="card-read-more">Read article →</span>
        </div>
      </a>
'''


def insert_listing_card(page, card):
    """Put the newest article first among the standard (non-featured) cards."""
    i = page.find("STANDARD ARTICLES")
    j = page.find("-->", i) if i != -1 else -1
    if j == -1:
        raise ValueError("articles page: 'STANDARD ARTICLES' marker not found")
    j += 3
    return page[:j] + "\n\n" + card + page[j:]


def remove_listing_card(page, slug):
    pattern = r'\n?[ \t]*<a class="article-card"\s+href="/articles/' + re.escape(slug) + r'\.html".*?</a>\n?'
    return re.sub(pattern, "\n", page, count=1, flags=re.S)


def listing_counts(page):
    """(total, Counter by lower-cased category slug) over unique article cards."""
    seen = {}
    for href, cat in re.findall(r'<a class="article-card[^"]*"\s+href="([^"]+)"\s+data-cat="([^"]+)"', page):
        seen[href] = cat.lower()
    return len(seen), Counter(seen.values())


PILL_CSS = """    .cat-pill .pill-count {
      font-size: 0.72rem; font-weight: 700; line-height: 1;
      padding: 3px 7px; border-radius: 999px;
      background: rgba(255,255,255,0.08); color: inherit; opacity: 0.85;
    }
    .cat-pill.active .pill-count { background: rgba(0,0,0,0.22); opacity: 1; }
"""

CAT_PARAM_JS = """    // Open the category from a ?cat=... link (used by the homepage category cards)
    (function () {
      const wanted = (new URLSearchParams(location.search).get('cat') || '').toLowerCase();
      const pill = wanted && pills.find(p => (p.dataset.cat || '').toLowerCase() === wanted);
      if (pill) pill.click();
    })();

"""


def refresh_listing_counts(page):
    """Write the number of published articles into each category pill (and the All pill)."""
    total, counts = listing_counts(page)

    def repl(m):
        cat = m.group(2)
        n = total if cat == "all" else counts.get(cat.lower(), 0)
        inner = re.sub(r'\s*<span class="pill-count">.*?</span>', "", m.group(3), flags=re.S).rstrip()
        return f'{m.group(1)}{inner} <span class="pill-count">{n}</span>\n          {m.group(4)}'

    page = re.sub(r'(<button class="cat-pill[^"]*" data-cat="([^"]+)"[^>]*>)(.*?)(</button>)', repl, page, flags=re.S)
    if "pill-count" in page and ".cat-pill .pill-count" not in page:
        k = page.find('    .cat-pill[data-cat="all"].active')
        if k != -1:
            page = page[:k] + PILL_CSS + page[k:]
    if "URLSearchParams(location.search).get('cat')" not in page and "    // Init count" in page:
        page = page.replace("    // Init count", CAT_PARAM_JS + "    // Init count", 1)
    return page


# ───────────────────────── homepage ─────────────────────────
def home_card(slug, title, excerpt, category, date_label, minutes):
    return f'''<a class="a-card" href="/articles/{slug}.html" data-c="{HOME_CODE[category]}">
        <div class="a-cat"><span class="dot"></span>{esc(category)}</div>
        <div class="a-title">{esc(title)}</div>
        <div class="a-excerpt">{esc(excerpt)}</div>
        <div class="a-meta">
          <span>🗓 {esc(date_label)} · ⏱ {minutes} min</span>
          <span class="a-read">Read →</span>
        </div>
      </a>'''


def insert_home_card(page, card, limit=MAX_HOME):
    """Newest article first in 'Recent articles', keep at most `limit`. The Featured guide is untouched."""
    m = re.search(r'(id="recent-heading".*?<div class="articles-grid">)(.*?)(</div>\s*</div>\s*<hr)', page, re.S)
    if not m:
        raise ValueError("homepage: 'Recent articles' grid not found")
    existing = re.findall(r'<a class="a-card".*?</a>', m.group(2), re.S)
    new_href = re.search(r'href="([^"]+)"', card).group(1)
    kept = [c for c in existing if re.search(r'href="([^"]+)"', c).group(1) != new_href]
    cards = ([card] + kept)[:limit]
    body = "\n\n      " + "\n\n      ".join(c.strip() for c in cards) + "\n\n    "
    return page[:m.start(2)] + body + page[m.end(2):]


def home_recent_count(page):
    m = re.search(r'id="recent-heading".*?<div class="articles-grid">(.*?)</div>\s*</div>\s*<hr', page, re.S)
    return len(re.findall(r'<a class="a-card"', m.group(1))) if m else 0


def refresh_home_counts(page, counts):
    """Update '<N> articles' on every homepage category card from the articles page counts."""
    def repl(m):
        n = counts.get(m.group(2).lower(), 0)
        return f'{m.group(1)}{n} {"article" if n == 1 else "articles"}{m.group(3)}'

    return re.sub(r'(href="/(?:articles/\?cat=|categories/)([^"]+?)(?:\.html)?"[^>]*class="cat-card".*?<div class="cat-count">)[^<]*(</div>)', repl, page, flags=re.S)


HOME_CS_VAR = "      --c-cs:  #F54927;\n"
HOME_CS_CSS = """    .a-card[data-c="cs"]::before  { background: var(--c-cs); }
    .a-card[data-c="cs"]:hover { border-color: var(--c-cs); }
    .a-card[data-c="cs"] .a-cat { color: var(--c-cs); }
    .a-card[data-c="cs"] .dot   { background: var(--c-cs); }
"""


def ensure_home_case_study_style(page):
    """Homepage cards for the Real Case Study category need their colour rules."""
    if "--c-cs" in page:
        return page
    page = re.sub(r"(      --c-oe:[^\n]*\n)", lambda m: m.group(1) + HOME_CS_VAR, page, count=1)
    page = re.sub(r'(    \.a-card\[data-c="oe"\] \.dot\s*\{[^}]*\}\n)', lambda m: m.group(1) + HOME_CS_CSS, page, count=1)
    return page


def related_links(listing_page, category, exclude_slug, limit=4):
    """(href, title) of the newest other articles in the same category, from the /articles/ page."""
    want = LIST_SLUG[category].lower()
    out = []
    for m in re.finditer(r'<a class="article-card[^"]*"\s+href="([^"]+)"\s+data-cat="([^"]+)"\s+data-title="([^"]*)"', listing_page):
        href, cat, title = m.group(1), m.group(2).lower(), html.unescape(m.group(3))
        if cat == want and not href.endswith("/" + exclude_slug + ".html") and href not in [o[0] for o in out]:
            out.append((href, title))
        if len(out) >= limit:
            break
    return out
