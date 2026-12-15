#!/usr/bin/env python3
"""Generate, validate and publish one evidence-linked PreventLoss article."""
import datetime as dt, html, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
BASE="https://preventloss.org"
MODEL=os.getenv("GEMINI_MODEL","gemini-3.5-flash-lite")
KEY=os.getenv("GEMINI_API_KEY","")
ART=ROOT/"articles"
LIST=ART/"index.html"
MAP=ROOT/"sitemap.xml"
TOPICS=ROOT/"editorial/topics.json"
CATS={"Loss Prevention":"loss-prevention","Inventory Management":"inventory-management","Procurement":"procurement","Internal Audit":"internal-audit","Cost Control":"cost-control","Operations Excellence":"operations-excellence","Real Case Study":"real-case-study"}
ICONS={"Loss Prevention":"🛡️","Inventory Management":"📦","Procurement":"🧾","Internal Audit":"🔎","Cost Control":"📊","Operations Excellence":"⚙️","Real Case Study":"📘"}
TRUSTED={"nrf.com","fmi.org","sba.gov","ftc.gov","fda.gov","osha.gov","cdc.gov","nist.gov","cisa.gov","usa.gov","gao.gov","sec.gov","irs.gov","dol.gov","bls.gov","usda.gov","epa.gov","census.gov","ascm.org","apics.org","cscmp.org"}

def stop(msg):
    print("QUALITY GATE FAILED: "+msg,file=sys.stderr); raise SystemExit(1)
def txt(x): return re.sub(r"\s+"," ",str(x or "")).strip()
def esc(x): return html.escape(txt(x),quote=True)
def slug(x): return re.sub(r"-+","-",re.sub(r"[^a-z0-9]+","-",str(x).lower())).strip("-")[:75].strip("-")
def words(x): return len(re.findall(r"\b[\w’'-]+\b",re.sub(r"<[^>]+>"," ",str(x))))
def api(prompt):
    if not KEY: stop("GEMINI_API_KEY secret is missing.")
    url=f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
    body={"systemInstruction":{"parts":[{"text":"You are the senior editor of PreventLoss.org, a US-focused B2B publication. Write original, precise, practical editorial content. Never invent sources, statistics, laws, quotations, case studies or personal experience. Distinguish recommendations from legal requirements."}]},
      "contents":[{"role":"user","parts":[{"text":prompt}]}],
      "generationConfig":{"temperature":0.4,"responseMimeType":"application/json","maxOutputTokens":12000}}
    req=urllib.request.Request(url,data=json.dumps(body).encode(),headers={"Content-Type":"application/json","x-goog-api-key":KEY},method="POST")
    result=None
    max_attempts=5
    retryable_statuses={429,500,502,503,504}
    for attempt in range(1,max_attempts+1):
        try:
            with urllib.request.urlopen(req,timeout=120) as r:
                result=json.loads(r.read())
            break
        except urllib.error.HTTPError as e:
            if e.code not in retryable_statuses or attempt==max_attempts:
                stop(f"Gemini API request failed after {attempt} attempt(s) (no publishing): HTTP {e.code}: {e.reason}")
            retry_after=e.headers.get("Retry-After","")
            try:
                delay=min(60,max(1,int(retry_after))) if retry_after else min(60,5*(2**(attempt-1)))
            except (TypeError,ValueError):
                delay=min(60,5*(2**(attempt-1)))
            print(f"Gemini returned HTTP {e.code}; retrying in {delay}s (attempt {attempt}/{max_attempts}).")
            time.sleep(delay)
        except (urllib.error.URLError,TimeoutError,ConnectionError) as e:
            if attempt==max_attempts:
                stop(f"Gemini API network request failed after {attempt} attempts (no publishing): {e}")
            delay=min(60,5*(2**(attempt-1)))
            print(f"Temporary Gemini network error; retrying in {delay}s (attempt {attempt}/{max_attempts}): {e}")
            time.sleep(delay)
    if result is None:
        stop(f"Gemini API request failed after {max_attempts} attempts (no publishing).")
    try: return json.loads(result["candidates"][0]["content"]["parts"][0]["text"])
    except Exception as e: stop(f"Gemini did not return valid structured JSON: {e}")

def source_ok(url):
    p=urllib.parse.urlparse(url); host=(p.hostname or "").lower()
    trusted=host.endswith(".gov") or host.endswith(".edu") or any(host==d or host.endswith("."+d) for d in TRUSTED)
    if p.scheme!="https" or not trusted: return False
    req=urllib.request.Request(url,headers={"User-Agent":"PreventLossEditorialBot/1.0"})
    try:
        with urllib.request.urlopen(req,timeout=15) as r:
            final=(urllib.parse.urlparse(r.geturl()).hostname or "").lower()
            return r.status==200 and (final.endswith(".gov") or final.endswith(".edu") or any(final==d or final.endswith("."+d) for d in TRUSTED))
    except Exception: return False

def validate(d,titles,slugs):
    required=("title","slug","category","primary_keyword","meta_description","excerpt","introduction","sections","faqs","conclusion","sources","editorial_review")
    if not isinstance(d,dict) or any(k not in d for k in required): stop("Missing required JSON fields.")
    d["title"]=txt(d["title"]); d["slug"]=slug(d["slug"])
    if not 35<=len(d["title"])<=85: stop("Title length must be 35–85 characters.")
    if not d["slug"] or d["slug"]+".html" in slugs: stop("Duplicate or invalid slug.")
    if d["category"] not in CATS: stop("Category is not one of the site's supported categories.")
    if any(d["title"].lower()==txt(x).lower() for x in titles): stop("Duplicate title.")
    if not 120<=len(txt(d["meta_description"]))<=165: stop("Meta description must be 120–165 characters.")
    if not 80<=len(txt(d["excerpt"]))<=220: stop("Excerpt must be 80–220 characters.")
    if not isinstance(d["introduction"],list) or len(d["introduction"])<2: stop("At least two intro paragraphs required.")
    if not isinstance(d["sections"],list) or not 6<=len(d["sections"])<=10: stop("Need 6–10 H2 sections.")
    if not isinstance(d["faqs"],list) or len(d["faqs"])<3: stop("Need at least three FAQs.")
    if not isinstance(d["sources"],list) or len(d["sources"])<3: stop("Need at least three sources.")
    review=d["editorial_review"]
    if not isinstance(review,dict) or int(review.get("score",0))<8 or review.get("unsupported_claims_removed") is not True: stop("Editorial self-review failed.")
    heads=[]
    for s in d["sections"]:
        if not isinstance(s,dict) or not txt(s.get("heading")) or not isinstance(s.get("paragraphs"),list) or not s["paragraphs"]: stop("Every section needs a heading and explanatory paragraphs.")
        heads.append(txt(s["heading"]).lower())
    if len(set(heads))!=len(heads): stop("Duplicate section headings.")
    wc=words(d["introduction"])+words(d["sections"])+words(d["conclusion"])
    if not 1100<=wc<=2600: stop(f"Body length {wc} words; required 1,100–2,600.")
    # Keep the original source order: section source_ids point to these positions.
    # Fail closed rather than dropping a source and silently changing citation indices.
    if not all(isinstance(s,dict) and s.get("name") and s.get("url") for s in d["sources"]):
        stop("Every reference must include a name and URL.")
    for s in d["sources"]:
        if not source_ok(s["url"]):
            stop("A reference URL was unreachable or outside the trusted-domain allowlist: "+str(s["url"]))
        time.sleep(.2)
    d["word_count"]=wc
    return d

def generate_html(d):
    today=dt.datetime.now(dt.timezone.utc).date(); date=today.isoformat()
    canonical=f'{BASE}/articles/{d["slug"]}.html'; title=d["title"]; cat=d["category"]
    mins=max(5,round(d["word_count"]/220))
    intro="".join(f"<p>{esc(p)}</p>" for p in d["introduction"])
    blocks=[]
    for n,s in enumerate(d["sections"],1):
        b=[f'<section id="section-{n}"><h2>{esc(s["heading"])}</h2>']
        b += [f"<p>{esc(p)}</p>" for p in s["paragraphs"]]
        if s.get("bullets"): b.append("<ul>"+"".join(f"<li>{esc(x)}</li>" for x in s["bullets"])+"</ul>")
        refs=[]
        for rid in s.get("source_ids",[]):
            try:
                x=d["sources"][int(rid)-1]; refs.append(f'<a href="{esc(x["url"])}" rel="noopener noreferrer">{esc(x["name"])}</a>')
            except Exception: pass
        if refs: b.append('<p class="muted">Further reading: '+" · ".join(refs)+"</p>")
        b.append("</section>"); blocks.append("".join(b))
    faq="".join(f'<details><summary>{esc(x["question"])}</summary><p>{esc(x["answer"])}</p></details>' for x in d["faqs"])
    refs="".join(f'<li><a href="{esc(x["url"])}" rel="noopener noreferrer">{esc(x["name"])}</a> — {esc(x.get("supports",""))}</li>' for x in d["sources"])
    article={"@context":"https://schema.org","@type":"Article","headline":title,"description":d["meta_description"],"datePublished":date,"dateModified":date,"author":{"@type":"Organization","name":"PreventLoss.org Editorial Team"},"publisher":{"@type":"Organization","name":"PreventLoss.org"},"mainEntityOfPage":{"@type":"WebPage","@id":canonical},"articleSection":cat,"wordCount":d["word_count"]}
    crumbs={"@context":"https://schema.org","@type":"BreadcrumbList","itemListElement":[{"@type":"ListItem","position":1,"name":"Home","item":BASE},{"@type":"ListItem","position":2,"name":"Articles","item":BASE+"/articles/"},{"@type":"ListItem","position":3,"name":cat,"item":BASE+"/articles/"},{"@type":"ListItem","position":4,"name":title,"item":canonical}]}
    return f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)} | PreventLoss.org</title><meta name="description" content="{esc(d["meta_description"])}">
<meta name="robots" content="index,follow,max-image-preview:large"><link rel="canonical" href="{canonical}">
<meta property="og:type" content="article"><meta property="og:site_name" content="PreventLoss.org"><meta property="og:title" content="{esc(title)}"><meta property="og:description" content="{esc(d["meta_description"])}"><meta property="og:url" content="{canonical}">
<meta property="article:published_time" content="{date}"><meta name="twitter:card" content="summary"><meta name="twitter:title" content="{esc(title)}"><meta name="twitter:description" content="{esc(d["meta_description"])}">
<script type="application/ld+json">{json.dumps(article,ensure_ascii=False).replace("</","<\\\\/")}</script><script type="application/ld+json">{json.dumps(crumbs,ensure_ascii=False).replace("</","<\\\\/")}</script>
<style>
:root{{--bg:#0f1117;--panel:#181c27;--text:#e5e7eb;--muted:#9ca3af;--accent:#60a5fa;--line:#293244}}*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--text);font:16px/1.8 system-ui,-apple-system,Segoe UI,sans-serif}}a{{color:var(--accent)}}.site-nav{{padding:18px max(5vw,20px);border-bottom:1px solid var(--line);display:flex;justify-content:space-between;align-items:center;gap:20px}}.logo{{font-size:1.25rem;font-weight:800;text-decoration:none;color:white}}.logo span{{color:#60a5fa}}.nav-links{{display:flex;gap:22px;list-style:none;margin:0;padding:0}}.nav-links a{{color:var(--muted);text-decoration:none}}.wrap{{max-width:1120px;margin:48px auto;padding:0 22px;display:grid;grid-template-columns:minmax(0,1fr) 260px;gap:44px}}.breadcrumb,.meta,.muted{{color:var(--muted);font-size:.88rem}}.badge{{color:#93c5fd;text-transform:uppercase;letter-spacing:.1em;font-size:.78rem;font-weight:800}}h1{{font-size:clamp(2.1rem,5vw,3.5rem);line-height:1.13;letter-spacing:-.04em;color:#fff;margin:12px 0}}.deck{{font-size:1.15rem;color:#cbd5e1}}.meta{{display:flex;gap:16px;flex-wrap:wrap}}.article-body h2{{font-size:1.65rem;line-height:1.25;color:#fff;margin:48px 0 16px}}.article-body p{{margin:0 0 18px}}.article-body li{{margin:8px 0}}.panel{{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:20px;height:fit-content}}.toc{{position:sticky;top:20px}}.toc h2{{font-size:1rem;margin:0 0 12px;color:#fff}}.toc a{{display:block;font-size:.85rem;padding:5px 0;text-decoration:none;color:var(--muted)}}details{{border-bottom:1px solid var(--line);padding:14px 0}}summary{{cursor:pointer;font-weight:700;color:#fff}}footer{{border-top:1px solid var(--line);padding:28px;text-align:center;color:var(--muted);font-size:.85rem}}@media(max-width:820px){{.wrap{{display:block;margin:28px auto}}.toc{{position:static;margin-bottom:30px}}.nav-links{{gap:12px}}}}
</style></head><body>
<nav class="site-nav"><a class="logo" href="/">Prevent<span>Loss</span>.org</a><ul class="nav-links"><li><a href="/articles/">Articles</a></li><li><a href="/about.html">About</a></li><li><a href="mailto:contact@preventloss.org">Contact</a></li></ul></nav>
<div class="wrap"><main id="main-content"><header><div class="breadcrumb"><a href="/">Home</a> › <a href="/articles/">Articles</a> › {esc(cat)}</div><div class="badge">{esc(ICONS[cat])} {esc(cat)}</div><h1>{esc(title)}</h1><p class="deck">{esc(d["excerpt"])}</p><div class="meta"><span>Published {today.strftime("%B %d, %Y")}</span><span>{mins} min read</span><span>PreventLoss.org Editorial Team</span></div></header>
<article class="article-body">{intro}{"".join(blocks)}<section id="conclusion"><h2>Conclusion</h2>{"".join(f"<p>{esc(p)}</p>" for p in d["conclusion"])}</section><section id="faqs"><h2>Frequently Asked Questions</h2>{faq}</section><section id="references"><h2>References and Further Reading</h2><ol>{refs}</ol></section></article></main>
<aside class="panel toc"><h2>In this article</h2><a href="#main-content">Introduction</a>{"".join(f'<a href="#section-{i}">{esc(s["heading"])}</a>' for i,s in enumerate(d["sections"],1))}<a href="#conclusion">Conclusion</a><a href="#faqs">FAQs</a><a href="#references">References</a></aside></div>
<footer>© {today.year} <a href="/">PreventLoss.org</a> — Practical loss prevention and operations guidance.<br><a href="/articles/">Articles</a> · <a href="/about.html">About</a> · <a href="/privacy.html">Privacy</a></footer><script src="/banner.js"></script></body></html>'''

def update_listing(d):
    s=LIST.read_text(encoding="utf-8")
    marker='<!-- Empty state (hidden by default) -->'
    if marker not in s or f'/articles/{d["slug"]}.html' in s: stop("Listing insertion marker missing or duplicate URL.")
    date=dt.datetime.now(dt.timezone.utc).strftime("%b %Y")
    card=f'''
      <a class="article-card" href="/articles/{d["slug"]}.html"
         data-cat="{CATS[d["category"]]}" data-title="{esc(d["title"])}" role="listitem">
        <div class="card-cat"><span class="dot"></span>{esc(d["category"])}</div>
        <div class="card-title">{esc(d["title"])}</div>
        <div class="card-excerpt">{esc(d["excerpt"])}</div>
        <div class="card-meta"><div class="card-meta-left">
          <span class="card-meta-item">🗓 {date}</span><span class="card-meta-item">⏱ {max(5,round(d["word_count"]/220))} min read</span>
        </div><span class="card-read-more">Read article →</span></div>
      </a>
'''
    LIST.write_text(s.replace(marker,card+"\n      "+marker,1),encoding="utf-8")

def update_sitemap(d):
    tree=ET.parse(MAP); root=tree.getroot(); ns=root.tag.split("}")[0]+"}" if root.tag.startswith("{") else ""
    target=f'{BASE}/articles/{d["slug"]}.html'
    for u in root.findall(f"{ns}url"):
        loc=u.find(ns+"loc")
        if loc is not None and loc.text==target: stop("URL already exists in sitemap.")
    u=ET.SubElement(root,ns+"url"); ET.SubElement(u,ns+"loc").text=target
    ET.SubElement(u,ns+"lastmod").text=dt.datetime.now(dt.timezone.utc).date().isoformat()
    ET.SubElement(u,ns+"changefreq").text="monthly"; ET.SubElement(u,ns+"priority").text="0.8"
    if ns: ET.register_namespace("",ns.strip("{}"))
    tree.write(MAP,encoding="utf-8",xml_declaration=True)

def main():
    roadmap=json.loads(TOPICS.read_text(encoding="utf-8"))
    listing=LIST.read_text(encoding="utf-8")
    titles=[html.unescape(x) for x in re.findall(r'data-title="([^"]+)"',listing,re.I)]
    slugs={p.name for p in ART.glob("*.html") if p.name!="index.html"}
    prompt=f"""Write one publish-ready evergreen PreventLoss.org article. Today: {dt.datetime.now(dt.timezone.utc).date()}.
Choose ONE roadmap item not already covered by these titles.
ROADMAP: {json.dumps(roadmap,ensure_ascii=False)}
EXISTING TITLES: {json.dumps(titles[-250:],ensure_ascii=False)}
Audience: US retailers, warehouse/DC managers, inventory controllers, procurement leaders and internal auditors.
Write 1,400–2,000 useful body words; answer intent early; include 6–10 distinct, fully developed H2 sections (aim for 8). Each section must have a clear, non-empty heading and at least two substantive paragraphs; do not count the introduction, conclusion, FAQs or references as H2 sections. Put workflows, checklists and examples within these sections. Include at least 3 useful FAQs and a concise conclusion. Use US English. Explain ownership, evidence, exceptions and follow-up. No filler, keyword stuffing, fabricated statistics/laws/quotes/cases or personal experience. Label hypothetical numbers and fictional examples. Give 3–5 real references from .gov/.edu, NRF, FMI, ASCM, APICS or CSCMP; only confident URLs. Return JSON only, no Markdown, with exact fields:
{{"title":"35–85 chars","slug":"lowercase-hyphenated","category":"exact roadmap category","primary_keyword":"...","secondary_keywords":["..."],"meta_description":"120–165 chars","excerpt":"80–220 chars","introduction":["paragraph","paragraph"],"sections":[{{"heading":"...","paragraphs":["..."],"bullets":["..."],"source_ids":[1]}}],"faqs":[{{"question":"...","answer":"..."}}],"conclusion":["..."],"sources":[{{"name":"...","url":"https://...","supports":"..."}}],"editorial_review":{{"score":8,"unsupported_claims_removed":true,"original_angle":"...","target_reader":"..."}}}}
Self-review score must be 8/10 or higher. Never claim live keyword volume research."""
    print("Generating article using",MODEL)
    generated=api(prompt)
    sections=generated.get("sections") if isinstance(generated,dict) else None
    sections_valid=(
        isinstance(sections,list)
        and 6<=len(sections)<=10
        and all(
            isinstance(section,dict)
            and txt(section.get("heading"))
            and isinstance(section.get("paragraphs"),list)
            and len(section["paragraphs"])>=2
            and all(txt(paragraph) for paragraph in section["paragraphs"])
            for section in sections
        )
    )
    sources=generated.get("sources") if isinstance(generated,dict) else None
    invalid_sources=[]
    if isinstance(sources,list):
        for source in sources:
            url=source.get("url") if isinstance(source,dict) else None
            if not url or not source_ok(url):
                invalid_sources.append(str(url or "(missing URL)"))
    else:
        invalid_sources.append("(missing sources array)")
    if not sections_valid or invalid_sources:
        reasons=[]
        if not sections_valid:
            reasons.append("incomplete H2 section structure")
        if invalid_sources:
            reasons.append("unreachable or untrusted source URLs: "+", ".join(invalid_sources))
        print("Article needs correction ("+"; ".join(reasons)+"); requesting one correction before full validation.")
        correction=prompt+"\n\nIMPORTANT CORRECTION: Return a complete corrected article as JSON using the exact same schema. The sections array MUST contain 6–10 distinct sections (aim for 8), each with a non-empty heading and at least two substantive, non-empty paragraphs. Do not count the introduction, conclusion, FAQs or references as sections. Replace these rejected source URLs with specific, directly relevant HTTPS resource pages on trusted domains that are reachable and support the article's claims: "+json.dumps(invalid_sources,ensure_ascii=False)+". Do not use a site's homepage as a substitute for a specific source. Never invent a URL or claim a source was checked if you cannot verify it; choose another trusted source instead. Preserve all other requirements and return JSON only."
        generated=api(correction)
    d=validate(generated,titles,slugs)
    path=ART/(d["slug"]+".html")
    if path.exists(): stop("Article file already exists.")
    path.write_text(generate_html(d),encoding="utf-8")
    update_listing(d); update_sitemap(d)
    print(f"Ready to commit: {path.name}; {d['word_count']} body words.")

if __name__=="__main__": main()
