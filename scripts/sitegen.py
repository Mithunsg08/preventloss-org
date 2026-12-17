#!/usr/bin/env python3
"""PreventLoss.org site generator.

One source of truth: content/articles.json (metadata for every article), content/articles/<slug>.json (the
validated body of each automated article) and content/pages/*.html (legal text). From those it renders the
homepage, article index, topic pages, About, legal pages, 404, new article pages, feed.xml, llms.txt and sitemap.xml.
Rendering is pure (returns {path: text}); callers write the files. Existing hand-made articles keep their own
HTML and are only listed here. Usage: python scripts/sitegen.py
"""
import datetime as dt
import hashlib
import html
import json
import re
import sys
from email.utils import format_datetime
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://preventloss.org"
SITE = "PreventLoss.org"
EMAIL = "contact@preventloss.org"
TOOL_URL = "https://opsreveal.preventloss.org/"
LINKEDIN = "https://www.linkedin.com/in/mithun-gs/"
CATEGORIES = [  # slug, name, one-line description for lists, topic-page description for search results
    ("loss-prevention", "Loss Prevention", "Theft, fraud and shrink: how losses happen and the controls that stop them.",
     "Loss prevention guides for retailers and operators: employee theft, shrinkage, fraud controls, investigations, cash handling and policies."),
    ("inventory-management", "Inventory Management", "Counts, accuracy and stock records that match what is on the shelf.",
     "Inventory management guides: cycle counts, record accuracy, valuation, safety stock, shrinkage and warehouse controls that keep stock records right."),
    ("procurement", "Procurement", "Buying controls, vendor fraud and paying only for what arrived.",
     "Procurement guides: purchasing controls, vendor fraud, three-way matching, supplier management and cost-saving practices for buyers."),
    ("internal-audit", "Internal Audit", "Testing controls, finding leakage and closing findings for good.",
     "Internal audit guides: risk-based planning, control testing, fraud risk assessment, evidence, reporting and follow-up for operations teams."),
    ("cost-control", "Cost Control", "Budgets, variances and margin you can defend.",
     "Cost control guides: budgeting, variance analysis, margin protection, cost to serve and practical ways to cut waste without hurting service."),
    ("operations-excellence", "Operations Excellence", "Standard work, safe sites and improvement that sticks.",
     "Operations excellence guides: SOPs, lean methods, KPIs, safety, continuous improvement and standard work for warehouses and stores."),
    ("real-case-study", "Case Studies", "Worked scenarios from the first signal to the fix.",
     "Case studies of fraud, shrink and process failures: how they were found, what caused them and the controls that fixed them."),
]
NAME = {s: n for s, n, _, _ in CATEGORIES}
BLURB = {s: b for s, _, b, _ in CATEGORIES}
SEO_DESC = {s: d for s, _, _, d in CATEGORIES}
NAMES_TO_SLUG = {n.lower(): s for s, n, _, _ in CATEGORIES}
NAMES_TO_SLUG["real case study"] = "real-case-study"  # the roadmap's older name for this topic


def esc(x):
    return html.escape(str(x), quote=True)


def txt(x):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", str(x or "")))).strip()


def asset_version():
    h = hashlib.sha1()
    for p in ("assets/css/site.css", "assets/js/site.js"):
        f = ROOT / p
        if f.exists():
            h.update(f.read_bytes())
    return h.hexdigest()[:8]


def fmt_date(iso, style="long"):
    d = dt.date.fromisoformat(iso[:10])
    return d.strftime("%B %-d, %Y") if style == "long" else d.strftime("%b %Y")


def ld(obj):
    return '<script type="application/ld+json">' + json.dumps(obj, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/") + "</script>"


def publisher():
    return {"@type": "Organization", "name": SITE, "url": BASE + "/", "logo": {"@type": "ImageObject", "url": BASE + "/assets/images/favicon.png", "width": 500, "height": 500}}


MITHUN = {"@type": "Person", "name": "Mithun GS", "url": BASE + "/about.html", "sameAs": [LINKEDIN],
          "jobTitle": "Loss prevention professional", "description": "Works on a loss prevention team at one of India's largest quick-commerce companies and chooses the topics covered on PreventLoss.org."}


def breadcrumb(items):
    return {"@context": "https://schema.org", "@type": "BreadcrumbList",
            "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": n, "item": u} for i, (n, u) in enumerate(items)]}


# ───────────────────────── shared page parts ─────────────────────────
FONTS = ("https://fonts.googleapis.com/css2?family=Hanken+Grotesk:wght@400;500;600&family=Newsreader:opsz,wght@6..72,400;6..72,500&display=swap")
ANALYTICS = ('<script async src="https://www.googletagmanager.com/gtag/js?id=G-45J6FRBJN0"></script>'
             '<script>window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments);}gtag("js",new Date());gtag("config","G-45J6FRBJN0");</script>'
             '<script>(function(c,l,a,r,i,t,y){c[a]=c[a]||function(){(c[a].q=c[a].q||[]).push(arguments)};t=l.createElement(r);t.async=1;t.src="https://www.clarity.ms/tag/"+i;y=l.getElementsByTagName(r)[0];y.parentNode.insertBefore(t,y);})(window,document,"clarity","script","xlrtp9eqdq");</script>')
ADSENSE = '<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=ca-pub-4248892604784415" crossorigin="anonymous"></script>'


def head(title, desc, path, image=None, kind="website", lds=(), published=None, modified=None, section=None, tags=(), ads=False, robots="index, follow, max-image-preview:large, max-snippet:-1, max-video-preview:-1"):
    url = BASE + path
    image = image or f"{BASE}/assets/images/og/default.png"
    v = asset_version()
    parts = [
        '<meta charset="utf-8">', '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">',
        f"<title>{esc(title)}</title>", f'<meta name="description" content="{esc(desc)}">', f'<link rel="canonical" href="{url}">',
        f'<meta name="robots" content="{robots}">', '<meta name="theme-color" content="#e5e1d8">', '<meta name="author" content="PreventLoss.org">',
        f'<meta property="og:site_name" content="{SITE}">', f'<meta property="og:type" content="{kind}">', f'<meta property="og:locale" content="en_US">',
        f'<meta property="og:title" content="{esc(title)}">', f'<meta property="og:description" content="{esc(desc)}">', f'<meta property="og:url" content="{url}">',
        f'<meta property="og:image" content="{image}">', '<meta property="og:image:width" content="1200">', '<meta property="og:image:height" content="630">',
        f'<meta property="og:image:alt" content="{esc(title)}">',
        '<meta name="twitter:card" content="summary_large_image">', f'<meta name="twitter:title" content="{esc(title)}">',
        f'<meta name="twitter:description" content="{esc(desc)}">', f'<meta name="twitter:image" content="{image}">',
    ]
    if kind == "article":
        parts += [f'<meta property="article:published_time" content="{esc(published)}">', f'<meta property="article:modified_time" content="{esc(modified or published)}">',
                  f'<meta property="article:section" content="{esc(section)}">', '<meta property="article:author" content="Mithun GS">']
        parts += [f'<meta property="article:tag" content="{esc(t)}">' for t in tags]
    parts += ['<link rel="icon" type="image/png" href="/assets/images/favicon.png">', '<link rel="apple-touch-icon" href="/assets/images/apple-touch-icon.png">',
              f'<link rel="alternate" type="application/rss+xml" title="{SITE} - latest articles" href="/feed.xml">',
              '<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>',
              f'<link rel="stylesheet" href="{FONTS}">', f'<link rel="stylesheet" href="/assets/css/site.css?v={v}">',
              "<script>document.documentElement.classList.add('js')</script>"]
    parts += [ld(x) for x in lds]
    parts += [ANALYTICS] + ([ADSENSE] if ads else [])
    return "<head>\n" + "\n".join(parts) + "\n</head>"


def nav(active="", skip="#top"):
    def cur(k):
        return ' aria-current="page"' if active == k else ""
    cols = "".join(f'<a href="/categories/{s}.html">{esc(n)}<span>{esc(b)}</span></a>' for s, n, b, _ in CATEGORIES)
    return f'''<header class="nav"><div class="wrap nav__bar">
<a class="skip-link" href="{skip}">Skip to content</a>
<a class="nav__logo" href="/"><span class="mark" aria-hidden="true"></span>{SITE}</a>
<nav class="nav__links" aria-label="Main">
<div class="nav__item"><a class="nav__link"{cur("articles")} href="/articles/">Articles</a></div>
<div class="nav__item"><a class="nav__link"{cur("topics")} href="/articles/">Topics</a><div class="nav__menu"><div class="wrap"><div class="cols">{cols}</div></div></div></div>
<div class="nav__item"><a class="nav__link"{cur("about")} href="/about.html">About</a></div>
<div class="nav__item"><a class="nav__link" href="mailto:{EMAIL}">Contact</a></div>
</nav>
<a class="btn btn--primary" href="/articles/">Read the latest</a>
<button class="nav__toggle" type="button" aria-expanded="false" aria-label="Menu"><svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true"><path d="M2 5h14M2 13h14" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg></button>
</div></header>'''


ARROW = '<svg class="m-arrow" viewBox="0 0 12 12" aria-hidden="true"><path class="m-arrow__stem" d="M1 6h8"/><path class="m-arrow__head" d="M4.5 2.5 8 6l-3.5 3.5"/></svg>'


def footer(close_title="Read what is new today", close_btn=("Read the latest", "/articles/")):
    topics = "".join(f'<li><a href="/categories/{s}.html">{esc(n)}</a></li>' for s, n, _, _ in CATEGORIES)
    year = dt.datetime.now(dt.timezone.utc).year
    return f'''<footer class="closing"><div class="wrap">
<h2>{esc(close_title)}</h2>
<div class="btn-row"><a class="btn btn--primary" href="{close_btn[1]}">{esc(close_btn[0])}{ARROW}</a><a class="btn" href="/feed.xml">Follow by RSS</a></div>
<div class="footer__grid">
<div class="footer__brand"><a class="nav__logo" href="/"><span class="mark" aria-hidden="true"></span>{SITE}</a><p>Practical loss prevention, inventory, procurement and audit guides. Free to read.</p></div>
<div class="footer__col"><h3>Topics</h3><ul>{topics}</ul></div>
<div class="footer__col"><h3>Site</h3><ul><li><a href="/articles/">All articles</a></li><li><a href="/about.html">About</a></li><li><a href="/feed.xml">RSS feed</a></li><li><a href="/llms.txt">For AI assistants</a></li><li><a href="mailto:{EMAIL}">Contact</a></li></ul></div>
</div>
<div class="footer__legal"><span>&copy; {year} {SITE}</span><span><a href="/privacy.html">Privacy</a> &nbsp; <a href="/terms.html">Terms</a></span></div>
</div></footer>'''


def page(path, title, desc, body, active="", counts=None, lds=(), **kw):
    counts = counts or {}
    close = kw.pop("close", {})
    return (f'<!doctype html>\n<html lang="en-US">\n{head(title, desc, path, lds=lds, **kw)}\n<body>\n{nav(active)}\n'
            f'<main id="top">\n{body}\n</main>\n{footer(**close)}\n<script src="/assets/js/site.js?v={asset_version()}" defer></script>\n</body>\n</html>\n')


# ───────────────────────── data ─────────────────────────
def load_articles():
    data = json.loads((ROOT / "content/articles.json").read_text(encoding="utf-8"))
    return sorted(data, key=lambda a: (a["published"], a["slug"]), reverse=True)


def counts_of(articles):
    c = {s: 0 for s, *_ in CATEGORIES}
    for a in articles:
        c[a["category"]] = c.get(a["category"], 0) + 1
    return c


def row(a, with_text=True):
    mins = a.get("minutes", 6)
    text = f'<span class="row__text">{esc(a["excerpt"])}</span>' if with_text else ""
    return (f'<a class="row" href="/articles/{a["slug"]}.html" data-cat="{a["category"]}" data-title="{esc(a["title"].lower())}">'
            f'<span class="row__title">{esc(a["title"])}</span>{text}'
            f'<span class="row__meta">{esc(NAME[a["category"]])}<br>{mins} min read</span></a>')


def article_list_ld(arts, name, url, desc):
    return {"@context": "https://schema.org", "@type": "CollectionPage", "name": name, "description": desc, "url": url, "inLanguage": "en-US",
            "isPartOf": {"@type": "WebSite", "name": SITE, "url": BASE + "/"}, "publisher": publisher(),
            "mainEntity": {"@type": "ItemList", "numberOfItems": len(arts),
                           "itemListElement": [{"@type": "ListItem", "position": i + 1, "url": f'{BASE}/articles/{a["slug"]}.html', "name": a["title"]} for i, a in enumerate(arts[:50])]}}


def words_markup(text, key=()):
    out = []
    for w in text.split(" "):
        bare = re.sub(r"\W", "", w).lower()
        out.append(f'<span class="w{" key" if bare in key else ""}">{esc(w)}</span>')
    return " ".join(out)


# ───────────────────────── pages ─────────────────────────
def render_home(arts, counts):
    total = len(arts)
    latest = arts[:10]
    featured = next((a for a in arts if a.get("featured")), arts[0])
    topic_rows = "".join(f'<li><a class="row" href="/categories/{s}.html"><span class="row__title">{esc(n)}</span><span class="row__text">{esc(b)}</span>'
                         f'<span class="row__meta">{counts.get(s, 0)} {"guide" if counts.get(s, 0) == 1 else "guides"}</span></a></li>' for s, n, b, _ in CATEGORIES)
    statement = words_markup("Most losses are not dramatic. They are a dock door nobody checked, a return nobody questioned and a stock count nobody trusted.",
                             key=("checked", "questioned", "trusted"))
    body = f'''<section class="hero" data-enter aria-labelledby="hero-h"><div class="wrap">
<h1 id="hero-h">Practical loss prevention for retail and warehouse teams <span class="muted">Plain guides on theft, shrink, inventory and fraud, built around the questions a real loss prevention team keeps getting.</span></h1>
<p class="lead">Every guide names its sources and ends with checks you can run this week. Free to read, no sign-up.</p>
<div class="btn-row"><a class="btn btn--primary" href="/articles/">Read the guides{ARROW}</a><a class="btn" href="/about.html">How this site is made</a></div>
<dl class="hero__facts"><div><dt>Guides</dt><dd>{total}</dd></div><div><dt>Topics</dt><dd>{len(CATEGORIES)}</dd></div><div><dt>New articles</dt><dd>Three a day</dd></div><div><dt>Price</dt><dd>Free</dd></div></dl>
</div></section>
<section class="section" id="topics" aria-labelledby="topics-h"><div class="wrap">
<div class="section-head"><h2 id="topics-h">Pick the problem you have this week</h2><p>Each topic lists every guide, newest first.</p></div>
<ul class="rows">{topic_rows}</ul></div></section>
<section class="moment" aria-label="Why this site exists"><div class="wrap"><p class="statement">{statement}</p></div></section>
<section class="section" id="start" aria-labelledby="start-h"><div class="wrap">
<div class="section-head"><h2 id="start-h">Start with the basics</h2></div>
<ul class="rows"><li>{row(featured)}</li></ul></div></section>
<section class="section" id="latest" aria-labelledby="latest-h"><div class="wrap">
<div class="section-head"><h2 id="latest-h">The latest guides</h2><p>Ten most recent. <a class="link" href="/articles/">See all {total}</a>.</p></div>
<div class="rows rows--compact" role="list">{"".join(row(a, False) for a in latest)}</div></div></section>
<section class="section" id="source" aria-labelledby="source-h"><div class="wrap split">
<div class="l"><h2 id="source-h">The questions come from the floor</h2></div>
<div class="r prose"><p>Mithun GS works on a loss prevention team at one of India&rsquo;s biggest quick-commerce companies. He chooses what gets covered here: the problems that keep coming back in that kind of work.</p>
<p>The site is designed, built and run with Claude, an AI assistant made by Anthropic. Articles are drafted with AI from Mithun&rsquo;s topic list, then held to named sources and automated checks before they go live.</p>
<p><a class="link" href="/about.html">Read how it works</a></p></div></div></section>'''
    lds = [{"@context": "https://schema.org", "@type": "WebSite", "name": SITE, "url": BASE + "/", "inLanguage": "en-US", "publisher": publisher(),
            "description": "Practical loss prevention, inventory, procurement, audit and cost control guides."},
           {"@context": "https://schema.org", **publisher(), "description": "Free practical guides on loss prevention, inventory, procurement, audit and cost control.", "founder": MITHUN}]
    title = "PreventLoss.org: practical loss prevention guides for retail and warehouses"
    desc = "Free, plain-English guides on stopping theft, shrink, inventory errors and procurement fraud. Topics chosen by a loss prevention professional; every guide names its sources."
    return page("/", title, desc, body, counts=counts, lds=lds, ads=True)


def render_articles_index(arts, counts):
    chips = [f'<li><a class="chip" href="/articles/" data-filter="all" aria-current="true">All <small>{len(arts)}</small></a></li>']
    chips += [f'<li><a class="chip" href="/categories/{s}.html" data-filter="{s}" aria-current="false">{esc(n)} <small>{counts.get(s, 0)}</small></a></li>' for s, n, _, _ in CATEGORIES]
    body = f'''<section class="page-head"><div class="wrap" data-enter><h1>Every guide, newest first</h1><p>{len(arts)} articles across {len(CATEGORIES)} topics. Filter by topic or search by title.</p></div></section>
<section class="section" style="border:0;padding-top:var(--s-6)"><div class="wrap">
<ul class="filters" aria-label="Filter by topic">{"".join(chips)}</ul>
<label class="visually-hidden" for="q" style="position:absolute;left:-9999px">Search articles</label>
<input class="search" id="q" type="search" placeholder="Search by title" autocomplete="off">
<div class="rows" data-article-list role="list" style="margin-top:var(--s-6)">{"".join(row(a) for a in arts)}</div>
<p class="empty" hidden>No article matches that. Try a shorter word, or clear the topic filter.</p></div></section>'''
    desc = f"All {len(arts)} PreventLoss.org guides on loss prevention, inventory management, procurement, internal audit, cost control and operations, newest first."
    lds = [article_list_ld(arts, "All articles", BASE + "/articles/", desc), breadcrumb([("Home", BASE + "/"), ("Articles", BASE + "/articles/")])]
    return page("/articles/", "All articles: loss prevention, inventory, procurement and audit guides | PreventLoss.org", desc, body, active="articles", counts=counts, lds=lds)


def render_topic(slug, arts, counts):
    name = NAME[slug]
    mine = [a for a in arts if a["category"] == slug]
    others = "".join(f'<li><a class="chip" href="/categories/{s}.html">{esc(n)} <small>{counts.get(s, 0)}</small></a></li>' for s, n, _, _ in CATEGORIES if s != slug)
    body = f'''<section class="page-head"><div class="wrap" data-enter><div class="crumbs"><a href="/">Home</a><span>/</span><a href="/articles/">Articles</a></div>
<h1>{esc(name)}</h1><p>{esc(SEO_DESC[slug])} {len(mine)} {"guide" if len(mine) == 1 else "guides"} so far.</p></div></section>
<section class="section" style="border:0;padding-top:var(--s-6)"><div class="wrap">
<div class="rows" role="list">{"".join(row(a) for a in mine) or '<p class="empty">The first guide in this topic is on its way.</p>'}</div>
<h2 style="margin-top:var(--s-9);font-size:var(--t-h3)">Other topics</h2><ul class="filters">{others}</ul></div></section>'''
    url = f"{BASE}/categories/{slug}.html"
    lds = [article_list_ld(mine, f"{name} guides", url, SEO_DESC[slug]), breadcrumb([("Home", BASE + "/"), ("Articles", BASE + "/articles/"), (name, url)])]
    p = page(f"/categories/{slug}.html", f"{name} guides and articles | PreventLoss.org", SEO_DESC[slug], body, active="topics", counts=counts, lds=lds, image=f"{BASE}/assets/images/og/{slug}.png")
    return p


def render_about(arts, counts):
    statement = words_markup("Nothing here is secret. It is the checking people already do, written down.", key=("secret", "written"))
    body = f'''<section class="page-head"><div class="wrap" data-enter><h1>A loss prevention notebook, made public</h1><p>Plain guides on the problems a real loss prevention team keeps running into.</p></div></section>
<section class="section" aria-labelledby="who-h"><div class="wrap split">
<div class="l"><h2 id="who-h">Who is behind it</h2></div>
<div class="r prose"><p>Mithun GS works on a loss prevention team at one of India&rsquo;s biggest quick-commerce companies. Every topic on this site is his choice: the questions that come up again and again in that work, from receiving and returns to stock counts, vendor payments and audits.</p>
<p>This is his own project. You can find him on <a href="{LINKEDIN}" rel="noopener me">LinkedIn</a>, or write to <a href="mailto:{EMAIL}">{EMAIL}</a>.</p></div></div></section>
<section class="moment" aria-label="In one line"><div class="wrap"><p class="statement">{statement}</p></div></section>
<section class="section" aria-labelledby="how-h"><div class="wrap split">
<div class="l"><h2 id="how-h">How the site is made</h2></div>
<div class="r prose"><p>The design, the code and the publishing system were built with Claude, an AI assistant from Anthropic. Mithun supplies the topics. New articles are drafted with AI from that list, three times a day.</p>
<p>Nothing is published on trust. Each draft has to pass automated checks first: it must name real sources from a fixed list of government, standards and research bodies, answer the question early, and avoid invented statistics, quotes and case studies. A draft that fails is rewritten or dropped.</p>
<p>That is a safety net. Judgement is still yours: read the sources linked at the end of each article before you act, and treat the guides as general information, not legal, tax or financial advice.</p></div></div></section>
<section class="section" aria-labelledby="rely-h"><div class="wrap split">
<div class="l"><h2 id="rely-h">What to expect</h2></div>
<div class="r"><ul class="fact-rows">
<li><b>Sources</b><span>Every article lists the sources it relies on at the end.</span></li>
<li><b>Corrections</b><span>If something is wrong, write to {EMAIL}. Fixes are made on the page.</span></li>
<li><b>Examples</b><span>Case studies written by the automated process are hypothetical and say so on the page.</span></li>
<li><b>Ads and tools</b><span>The site may show ads. Ads never decide what is written. The free <a class="link" href="{TOOL_URL}" rel="noopener">OpsReveal audit tool</a> is our own and runs in your browser.</span></li>
<li><b>Cost</b><span>Free to read. No account, no sign-up.</span></li></ul></div></div></section>'''
    lds = [{"@context": "https://schema.org", "@type": "AboutPage", "name": f"About {SITE}", "url": BASE + "/about.html", "inLanguage": "en-US", "mainEntity": publisher(), "author": MITHUN},
           breadcrumb([("Home", BASE + "/"), ("About", BASE + "/about.html")])]
    desc = "PreventLoss.org covers loss prevention, inventory and procurement. Topics come from Mithun GS, who works in loss prevention; the site is built and run with Claude."
    return page("/about.html", f"About {SITE}: who writes it and how it is made", desc, body, active="about", counts=counts, lds=lds, close={"close_title": "Read the guides", "close_btn": ("Browse all articles", "/articles/")})


def render_legal(slug, title, desc, counts):
    frag = (ROOT / f"content/pages/{slug}.html").read_text(encoding="utf-8")
    body = f'<section class="page-head"><div class="wrap" data-enter><h1>{esc(title)}</h1></div></section><section><div class="wrap"><div class="legal">{frag}</div></div></section>'
    return page(f"/{slug}.html", f"{title} | {SITE}", desc, body, counts=counts, lds=[breadcrumb([("Home", BASE + "/"), (title, f"{BASE}/{slug}.html")])])


def render_404(counts):
    body = '''<section class="hero" data-enter><div class="wrap"><h1>That page is not here</h1><p class="lead">The link may be old or mistyped. These will get you back on track.</p>
<div class="btn-row"><a class="btn btn--primary" href="/articles/">Browse all articles</a><a class="btn" href="/">Go to the homepage</a></div></div></section>'''
    return page("/404.html", f"Page not found | {SITE}", "This page does not exist. Browse all PreventLoss.org guides.", body, counts=counts, robots="noindex, follow")


# ───────────────────────── automated article pages ─────────────────────────
def render_article(d, meta, arts, counts):
    slug, cat = d["slug"], meta["category"]
    url = f"{BASE}/articles/{slug}.html"
    mins = meta["minutes"]
    pub, mod = meta["published"], meta.get("modified") or meta["published"]
    toc = "".join(f'<li><a href="#s{n}">{esc(s["heading"])}</a></li>' for n, s in enumerate(d["sections"], 1))
    kt = ""
    if d.get("key_takeaways"):
        kt = '<aside class="takeaways" aria-label="Key takeaways"><h2>Key takeaways</h2><ul>' + "".join(f"<li>{esc(x)}</li>" for x in d["key_takeaways"]) + "</ul></aside>"
    intro = "".join(f"<p>{esc(p)}</p>" for p in d["introduction"])
    secs = []
    for n, s in enumerate(d["sections"], 1):
        b = [f'<h2 id="s{n}">{esc(s["heading"])}</h2>'] + [f"<p>{esc(p)}</p>" for p in s["paragraphs"]]
        if s.get("bullets"):
            b.append("<ul>" + "".join(f"<li>{esc(x)}</li>" for x in s["bullets"]) + "</ul>")
        refs = []
        for rid in s.get("source_ids", []):
            try:
                x = d["sources"][int(rid) - 1]
                refs.append(f'<a href="{esc(x["url"])}" rel="noopener noreferrer">{esc(x["name"])}</a>')
            except (IndexError, ValueError, TypeError):
                pass
        if refs:
            b.append('<p class="muted">Sources for this section: ' + ", ".join(refs) + ".</p>")
        secs.append("".join(b))
    faq = "".join(f'<div><h3>{esc(x["question"])}</h3><p>{esc(x["answer"])}</p></div>' for x in d["faqs"])
    concl = "".join(f"<p>{esc(p)}</p>" for p in d["conclusion"])
    srcs = "".join(f'<li><a href="{esc(x["url"])}" rel="noopener noreferrer">{esc(x["name"])}</a><small>{esc(x.get("supports", ""))}</small></li>' for x in d["sources"])
    related = [a for a in arts if a["category"] == cat and a["slug"] != slug][:4]
    rel_html = ""
    if related:
        rel_html = ('<section class="related" aria-labelledby="rel-h"><h2 id="rel-h">More on ' + esc(NAME[cat]) + '</h2><div class="rows rows--compact">' + "".join(row(a, False) for a in related) +
                    f'</div><p style="margin-top:var(--s-5)"><a class="link" href="/categories/{cat}.html">All {esc(NAME[cat])} guides</a></p></section>')
    body = f'''<div class="progress" aria-hidden="true"></div>
<header class="article-head"><div class="wrap" data-enter>
<div class="crumbs"><a href="/">Home</a><span>/</span><a href="/articles/">Articles</a><span>/</span><a href="/categories/{cat}.html">{esc(NAME[cat])}</a></div>
<h1>{esc(d["title"])}</h1><p class="deck">{esc(d["excerpt"])}</p>
<div class="byline"><span>{fmt_date(pub)}</span><span>{mins} min read</span><span>Topic by <a href="/about.html">Mithun GS</a></span></div></div></header>
<div class="wrap article-layout">
<nav class="toc" aria-label="On this page"><h2>On this page</h2><ol>{toc}<li><a href="#faq">Questions</a></li><li><a href="#sources">Sources</a></li></ol></nav>
<article class="article-body">{kt}<div class="prose">{intro}{"".join(secs)}<h2 id="conclusion">Where to start</h2>{concl}
<h2 id="faq">Questions people ask</h2><div class="faq">{faq}</div>
<h2 id="sources">Sources</h2><div class="sources"><ol>{srcs}</ol></div></div>
<aside class="about-note"><strong>About this article.</strong> Mithun GS, who works in loss prevention, chose the topic. It was drafted with AI and checked against the sources above. General information, not legal or financial advice. <a class="link" href="/about.html">How we make these</a>.</aside>
{rel_html}
<aside class="tool-promo" style="margin-top:var(--s-8);max-width:var(--measure)"><h2>Want to check your own numbers?</h2><p>OpsReveal is our free audit tool. It looks at procurement costs and inventory risk in your browser, and nothing is uploaded.</p><a class="btn" href="{TOOL_URL}" rel="noopener" target="_blank">Open OpsReveal</a></aside>
</article></div>'''
    art = {"@context": "https://schema.org", "@type": "Article", "headline": d["title"], "description": d["meta_description"], "image": [f"{BASE}/assets/images/og/{cat}.png"],
           "datePublished": pub, "dateModified": mod, "author": publisher(), "contributor": MITHUN, "publisher": publisher(), "mainEntityOfPage": {"@type": "WebPage", "@id": url},
           "articleSection": NAME[cat], "wordCount": d.get("word_count"), "inLanguage": "en-US", "isAccessibleForFree": True,
           "keywords": ", ".join(txt(x) for x in [d.get("primary_keyword")] + list(d.get("secondary_keywords") or [])[:8] if txt(x)), "timeRequired": f"PT{mins}M",
           "citation": [x["url"] for x in d["sources"]], "speakable": {"@type": "SpeakableSpecification", "cssSelector": [".deck", ".takeaways"]}}
    faq_ld = {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [{"@type": "Question", "name": txt(x["question"]), "acceptedAnswer": {"@type": "Answer", "text": txt(x["answer"])}} for x in d["faqs"]]}
    crumbs = breadcrumb([("Home", BASE + "/"), ("Articles", BASE + "/articles/"), (NAME[cat], f"{BASE}/categories/{cat}.html"), (d["title"], url)])
    title = f'{d["title"]} | {SITE}' if len(d["title"]) + 17 <= 65 else d["title"]
    return page(f"/articles/{slug}.html", title, d["meta_description"], body, active="articles", counts=counts, lds=[art, crumbs, faq_ld], kind="article",
                image=f"{BASE}/assets/images/og/{cat}.png", published=pub, modified=mod, section=NAME[cat], tags=[txt(x) for x in (d.get("secondary_keywords") or [])[:5]])


# ───────────────────────── feed, llms.txt, sitemap ─────────────────────────
def render_feed(arts):
    latest = arts[:30]
    stamp = lambda a: dt.datetime.fromisoformat(a["published"][:10] + "T00:00:00+00:00")
    last = stamp(latest[0]) if latest else dt.datetime(2026, 6, 1, tzinfo=dt.timezone.utc)
    items = "\n".join(f'''    <item>
      <title>{xml_escape(a["title"])}</title>
      <link>{BASE}/articles/{a["slug"]}.html</link>
      <guid isPermaLink="true">{BASE}/articles/{a["slug"]}.html</guid>
      <pubDate>{format_datetime(stamp(a))}</pubDate>
      <category>{xml_escape(NAME[a["category"]])}</category>
      <description>{xml_escape(a["description"])}</description>
    </item>''' for a in latest)
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">
  <channel>
    <title>{SITE} - latest articles</title>
    <link>{BASE}/</link>
    <description>Practical loss prevention, inventory, procurement, audit and cost control guides.</description>
    <language>en-us</language>
    <lastBuildDate>{format_datetime(last)}</lastBuildDate>
    <atom:link href="{BASE}/feed.xml" rel="self" type="application/rss+xml" />
{items}
  </channel>
</rss>
'''


def render_llms(arts, counts):
    L = [f"# {SITE}", "", "> Free, practical guides for businesses on loss prevention, inventory management, procurement, internal audit, cost control and operations. "
         "Topics are chosen by Mithun GS, who works in loss prevention at a large Indian quick-commerce company. The site is built and run with Claude; "
         "articles are drafted with AI and held to named primary sources and automated quality checks.", "",
         "Every article lists its sources, includes FAQs and key takeaways, and is free to read. Content is general information, not legal, tax or financial advice.", "",
         "## Start here", "", f"- [All articles]({BASE}/articles/): every guide, newest first", f"- [About]({BASE}/about.html): who chooses the topics and how the site is made",
         f"- [RSS feed]({BASE}/feed.xml): the 30 newest articles", f"- [Sitemap]({BASE}/sitemap.xml): every indexable URL", ""]
    for s, n, _, d in CATEGORIES:
        mine = [a for a in arts if a["category"] == s]
        if not mine:
            continue
        L += [f"## {n}", "", f"- [{n} topic page]({BASE}/categories/{s}.html): {d} ({len(mine)} articles)"]
        L += [f"- [{a['title']}]({BASE}/articles/{a['slug']}.html): {a['description']}" for a in mine[:12]]
        L.append("")
    L += ["## Optional", "", f"- [Privacy]({BASE}/privacy.html)", f"- [Terms]({BASE}/terms.html)", ""]
    return "\n".join(L)


def render_sitemap(arts):
    today = max((a.get("modified") or a["published"])[:10] for a in arts)
    rows = [("/", today, "daily", "1.0"), ("/articles/", today, "daily", "0.9")]
    for s, *_ in CATEGORIES:
        mine = [a for a in arts if a["category"] == s]
        if mine:
            rows.append((f"/categories/{s}.html", max((a.get("modified") or a["published"])[:10] for a in mine), "daily", "0.8"))
    rows += [("/about.html", "2026-12-16", "monthly", "0.6"), ("/privacy.html", "2026-12-16", "yearly", "0.3"), ("/terms.html", "2026-12-16", "yearly", "0.3")]
    rows += [(f'/articles/{a["slug"]}.html', (a.get("modified") or a["published"])[:10], "monthly", "0.7") for a in arts]
    body = "\n".join(f"  <url>\n    <loc>{BASE}{p}</loc>\n    <lastmod>{m}</lastmod>\n    <changefreq>{c}</changefreq>\n    <priority>{pr}</priority>\n  </url>" for p, m, c, pr in rows)
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{body}\n</urlset>\n'


# ───────────────────────── build ─────────────────────────
def render_site(arts, bodies):
    """arts: article metadata list (any order); bodies: {slug: validated article dict} for automated articles."""
    arts = sorted(arts, key=lambda a: (a["published"], a["slug"]), reverse=True)
    counts = counts_of(arts)
    out = {"index.html": render_home(arts, counts), "articles/index.html": render_articles_index(arts, counts), "about.html": render_about(arts, counts),
           "privacy.html": render_legal("privacy", "Privacy policy", "How PreventLoss.org handles data, cookies and analytics.", counts),
           "terms.html": render_legal("terms", "Terms of use", "Terms for using PreventLoss.org and its guides.", counts), "404.html": render_404(counts),
           "feed.xml": render_feed(arts), "llms.txt": render_llms(arts, counts), "sitemap.xml": render_sitemap(arts)}
    for s, *_ in CATEGORIES:
        out[f"categories/{s}.html"] = render_topic(s, arts, counts)
    by = {a["slug"]: a for a in arts}
    for slug, d in bodies.items():
        out[f"articles/{slug}.html"] = render_article(d, by[slug], arts, counts)
    return out


def load_bodies(arts):
    bodies = {}
    for a in arts:
        f = ROOT / "content/articles" / f'{a["slug"]}.json'
        if f.exists():
            bodies[a["slug"]] = json.loads(f.read_text(encoding="utf-8"))
    return bodies


def write_all(out):
    for rel, text in out.items():
        p = ROOT / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        if not p.exists() or p.read_text(encoding="utf-8") != text:
            p.write_text(text, encoding="utf-8")


def main():
    arts = load_articles()
    write_all(render_site(arts, load_bodies(arts)))
    print(f"Site rendered: {len(arts)} articles.")


if __name__ == "__main__":
    sys.exit(main())
