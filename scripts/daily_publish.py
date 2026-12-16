#!/usr/bin/env python3
"""Generate, validate and publish one evidence-linked PreventLoss article."""
import datetime as dt, html, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parent))
import site_pages
import build_discovery

ROOT=Path(__file__).resolve().parents[1]
BASE="https://preventloss.org"
MODEL=os.getenv("GEMINI_MODEL","gemini-3.5-flash-lite")
KEY=os.getenv("GEMINI_API_KEY","")
ART=ROOT/"articles"
HOME=ROOT/"index.html"
LIST=ART/"index.html"
MAP=ROOT/"sitemap.xml"
TOPICS=ROOT/"editorial/topics.json"
CATS={"Loss Prevention":"loss-prevention","Inventory Management":"inventory-management","Procurement":"procurement","Internal Audit":"internal-audit","Cost Control":"cost-control","Operations Excellence":"operations-excellence","Real Case Study":"real-case-study"}
CATEGORY_SOURCE_TOPICS={"Loss Prevention":"loss-prevention","Inventory Management":"inventory","Procurement":"procurement","Internal Audit":"internal-audit","Cost Control":"cost-control","Operations Excellence":"operations","Real Case Study":None}
ICONS={"Loss Prevention":"🛡️","Inventory Management":"📦","Procurement":"🧾","Internal Audit":"🔎","Cost Control":"📊","Operations Excellence":"⚙️","Real Case Study":"📘"}
SOURCE_CATALOG_PATH=ROOT/"editorial/source_catalog.json"


def load_source_catalog():
    try:
        items=json.loads(SOURCE_CATALOG_PATH.read_text(encoding="utf-8"))
    except Exception as e:
        stop(f"Could not load curated source catalog: {e}")
    if not isinstance(items,list) or len(items)<3:
        stop("Curated source catalog must contain at least three entries.")
    by_id={}
    for item in items:
        if not isinstance(item,dict) or not all(isinstance(item.get(k),str) and item[k].strip() for k in ("id","name","url","supports")):
            stop("Every curated source needs id, name, URL and support description.")
        parsed=urllib.parse.urlparse(item["url"])
        if parsed.scheme!="https" or not parsed.hostname or item["id"] in by_id:
            stop("Curated source catalog contains an invalid URL or duplicate ID.")
        by_id[item["id"]]=item
    return by_id

def eligible_sources_by_category(catalog):
    """Return only catalog entries explicitly approved for each article category."""
    return {
        category: [
            {"id": item["id"], "name": item["name"], "url": item["url"], "supports": item["supports"]}
            for item in catalog.values()
            if required_topic is None or required_topic in item.get("topics", [])
        ]
        for category, required_topic in CATEGORY_SOURCE_TOPICS.items()
    }

class QualityGateError(SystemExit):
    """A failed gate. Subclasses SystemExit so an uncaught failure still exits non-zero (nothing is published)."""
    def __init__(self,msg,fatal=False):
        super().__init__(1); self.msg=msg; self.fatal=fatal

def stop(msg,fatal=False):
    print("QUALITY GATE FAILED: "+msg,file=sys.stderr,flush=True)
    if os.getenv("GITHUB_ACTIONS"):  # also shown as an annotation on the run page
        print("::error title=Editorial quality gate::"+msg.replace("%","%25").replace("\r"," ").replace("\n"," ")[:800],flush=True)
    raise QualityGateError(msg,fatal)
def txt(x): return re.sub(r"\s+"," ",str(x or "")).strip()
def esc(x): return html.escape(txt(x),quote=True)
def slug(x): return re.sub(r"-+","-",re.sub(r"[^a-z0-9]+","-",str(x).lower())).strip("-")[:75].strip("-")
def words(x): return len(re.findall(r"\b[\w’'-]+\b",re.sub(r"<[^>]+>"," ",str(x))))
FALLBACK_MODELS=[m.strip() for m in os.getenv("GEMINI_FALLBACK_MODELS","").split(",") if m.strip()]
DEBUG_DIR=Path(os.getenv("EDITORIAL_DEBUG_DIR","/tmp/editorial-debug"))
SYSTEM_PROMPT="You are the senior editor of PreventLoss.org, a US-focused B2B publication. Write original, precise, practical editorial content. Never invent sources, statistics, laws, quotations, case studies or personal experience. Distinguish recommendations from legal requirements."

class ModelUnavailable(Exception):
    """The configured Gemini model does not exist or is not enabled for this key."""

def debug_save(name,content):
    """Keep the last raw model response so a failed run can be inspected (uploaded as a workflow artifact)."""
    try:
        DEBUG_DIR.mkdir(parents=True,exist_ok=True)
        text=content if isinstance(content,str) else json.dumps(content,indent=2,ensure_ascii=False)
        (DEBUG_DIR/name).write_text(text,encoding="utf-8")
    except OSError:
        pass

def error_detail(e):
    """Readable message from a Gemini HTTP error body (never contains the API key)."""
    try: body=e.read().decode("utf-8","replace")
    except Exception: body=""
    try: body=json.loads(body)["error"]["message"]
    except Exception: pass
    return txt(body)[:500] or str(e.reason)

def retry_delay(attempt,retry_after=""):
    try: return min(60,max(1,int(retry_after))) if retry_after else min(60,5*(2**(attempt-1)))
    except (TypeError,ValueError): return min(60,5*(2**(attempt-1)))

def call_gemini(prompt,model):
    url=f"https://generativelanguage.googleapis.com/v1beta/models/{urllib.parse.quote(model,safe='.-_')}:generateContent"
    body={"systemInstruction":{"parts":[{"text":SYSTEM_PROMPT}]},
          "contents":[{"role":"user","parts":[{"text":prompt}]}],
          "generationConfig":{"responseMimeType":"application/json","maxOutputTokens":16000}}
    data=json.dumps(body).encode()
    max_attempts=5
    for attempt in range(1,max_attempts+1):
        req=urllib.request.Request(url,data=data,headers={"Content-Type":"application/json","x-goog-api-key":KEY},method="POST")
        try:
            with urllib.request.urlopen(req,timeout=180) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            detail=error_detail(e)
            if e.code==404 or (e.code==400 and "model" in detail.lower()):
                raise ModelUnavailable(f"{model}: HTTP {e.code}: {detail}")
            if e.code in (400,401,403):
                stop(f"Gemini rejected the request (HTTP {e.code}): {detail}. Check the GEMINI_API_KEY secret and that its Google project has the Gemini API enabled.",fatal=True)
            if e.code==429 and re.search(r"per ?day|daily",detail,re.I):
                stop(f"Gemini free-tier daily quota is exhausted: {detail}",fatal=True)
            if e.code not in {429,500,502,503,504} or attempt==max_attempts:
                stop(f"Gemini API request failed after {attempt} attempt(s): HTTP {e.code}: {detail}",fatal=e.code==429)
            delay=retry_delay(attempt,e.headers.get("Retry-After",""))
            print(f"Gemini returned HTTP {e.code} ({detail[:120]}); retrying in {delay}s (attempt {attempt}/{max_attempts}).",flush=True)
            time.sleep(delay)
        except (urllib.error.URLError,TimeoutError,ConnectionError) as e:
            if attempt==max_attempts:
                stop(f"Gemini API network request failed after {attempt} attempts: {e}",fatal=True)
            delay=retry_delay(attempt)
            print(f"Temporary Gemini network error; retrying in {delay}s (attempt {attempt}/{max_attempts}): {e}",flush=True)
            time.sleep(delay)

def extract_text(result):
    feedback=result.get("promptFeedback") or {}
    if feedback.get("blockReason"):
        stop("Gemini blocked the prompt: "+str(feedback["blockReason"]))
    candidates=result.get("candidates") or []
    if not candidates:
        stop("Gemini returned no candidates.")
    cand=candidates[0]
    parts=(cand.get("content") or {}).get("parts") or []
    text="".join(p.get("text","") for p in parts if isinstance(p,dict) and not p.get("thought"))
    if not text.strip():
        stop("Gemini returned an empty response (finishReason="+str(cand.get("finishReason"))+").")
    return text,cand.get("finishReason")

def parse_model_json(text,finish=None):
    t=re.sub(r"^```(?:json)?\s*|\s*```$","",text.strip(),flags=re.I).strip()
    try: return json.loads(t)
    except ValueError: pass
    a,b=t.find("{"),t.rfind("}")
    if a!=-1 and b>a:
        try: return json.loads(t[a:b+1])
        except ValueError: pass
    stop("Gemini did not return valid JSON."+(" The response was cut off (MAX_TOKENS)." if finish=="MAX_TOKENS" else ""))

def api(prompt):
    if not KEY:
        stop("GEMINI_API_KEY secret is missing or empty. Add it under Settings → Secrets and variables → Actions.",fatal=True)
    last=None
    for model in dict.fromkeys([MODEL]+FALLBACK_MODELS):
        try:
            result=call_gemini(prompt,model)
        except ModelUnavailable as e:
            print(f"Model unavailable, trying the next one: {e}",flush=True); last=e; continue
        debug_save("last_response.json",result)
        text,finish=extract_text(result)
        print(f"Gemini model {model} finished ({finish}); {len(text)} characters.",flush=True)
        return parse_model_json(text,finish)
    stop(f"None of the configured Gemini models is available ({last}). Set GEMINI_MODEL to a current free-tier model.",fatal=True)

def validate_sources(sources, catalog, category=None):
    if not isinstance(sources,list) or len(sources)<3:
        stop("Need at least three curated sources.")
    required_topic=CATEGORY_SOURCE_TOPICS.get(category)
    seen=set()
    for source in sources:
        if not isinstance(source,dict):
            stop("Each source must be an object from the curated source catalog.")
        source_id=source.get("id")
        if not isinstance(source_id,str) or source_id not in catalog:
            stop("A reference was not selected from the curated source catalog: "+str(source_id))
        if source_id in seen:
            stop("Duplicate source IDs are not allowed.")
        seen.add(source_id)
        approved=catalog[source_id]
        if required_topic and required_topic not in approved.get("topics",[]):
            stop("A selected source is not tagged as relevant to category "+str(category)+": "+source_id)
        for field in ("name","url"):
            if source.get(field)!=approved[field]:
                stop("A curated source was modified: "+source_id+" ("+field+").")
        # Publish the editor-approved description, never model-written source metadata.
        source["supports"]=approved["supports"]
    return sources

def score_of(review):
    try: return float(review.get("score",0))
    except (TypeError,ValueError): return 0

def validate(d,titles,slugs,catalog):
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
    if not isinstance(review,dict) or score_of(review)<8 or review.get("unsupported_claims_removed") is not True: stop("Editorial self-review failed.")
    heads=[]
    for s in d["sections"]:
        if not isinstance(s,dict) or not txt(s.get("heading")) or not isinstance(s.get("paragraphs"),list) or not s["paragraphs"]: stop("Every section needs a heading and explanatory paragraphs.")
        heads.append(txt(s["heading"]).lower())
    if len(set(heads))!=len(heads): stop("Duplicate section headings.")
    for k in ("introduction","conclusion"):
        if not isinstance(d[k],list) or not d[k] or not all(isinstance(x,str) and txt(x) for x in d[k]): stop(f"'{k}' must be a list of non-empty paragraphs.")
    for sec in d["sections"]:
        if not all(isinstance(x,str) and txt(x) for x in sec["paragraphs"]): stop("Section paragraphs must be non-empty strings.")
        if sec.get("bullets") is not None and (not isinstance(sec["bullets"],list) or not all(isinstance(x,str) for x in sec["bullets"])): stop("Section bullets must be a list of strings.")
    if not all(isinstance(f,dict) and txt(f.get("question")) and txt(f.get("answer")) for f in d["faqs"]): stop("Every FAQ needs a question and an answer.")
    if not txt(d["primary_keyword"]): stop("Primary keyword is missing.")
    kt=d.get("key_takeaways")
    if not isinstance(kt,list) or not 3<=len(kt)<=5 or not all(isinstance(x,str) and 40<=len(txt(x))<=260 for x in kt): stop("key_takeaways must be 3-5 sentences of 40-260 characters each.")
    wc=words(d["introduction"])+words(d["sections"])+words(d["conclusion"])
    if not 1100<=wc<=2600: stop(f"Body length {wc} words; required 1,100–2,600.")
    validate_sources(d["sources"],catalog,d["category"])
    used_refs=set()
    for section in d["sections"]:
        if not isinstance(section.get("paragraphs"),list) or len(section["paragraphs"])<2 or not all(txt(p) for p in section["paragraphs"]):
            stop("Every H2 section needs at least two substantive, non-empty paragraphs.")
        refs=section.get("source_ids",[])
        if not isinstance(refs,list) or not refs:
            stop("Every H2 section must cite at least one source.")
        for ref in refs:
            if not isinstance(ref,int) or isinstance(ref,bool) or ref<1 or ref>len(d["sources"]):
                stop("A section contains an invalid source_ids reference.")
            used_refs.add(ref)
    if used_refs!=set(range(1,len(d["sources"])+1)):
        stop("Every selected source must be cited by at least one H2 section.")
    d["word_count"]=wc
    return d

GA='<script async src="https://www.googletagmanager.com/gtag/js?id=G-45J6FRBJN0"></script><script>window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments);}gtag("js",new Date());gtag("config","G-45J6FRBJN0");</script>'

def ld(obj):
    return '<script type="application/ld+json">'+json.dumps(obj,ensure_ascii=False).replace("</","<\\/")+"</script>"

def generate_html(d):
    today=dt.datetime.now(dt.timezone.utc).date(); date=today.isoformat()
    canonical=f'{BASE}/articles/{d["slug"]}.html'; title=d["title"]; cat=d["category"]
    mins=max(5,round(d["word_count"]/220))
    cslug=site_pages.LIST_SLUG[cat].lower(); hub=f"{BASE}/categories/{cslug}.html"; img=f"{BASE}/assets/images/og/{cslug}.png"
    stamp=dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()
    ttag=f"{title} | PreventLoss.org" if len(title)+17<=65 else title
    tags="".join(f'<meta property="article:tag" content="{esc(txt(x))}">' for x in list(d.get("secondary_keywords") or [])[:5] if txt(x))
    takeaways=('<aside class="takeaways" aria-label="Key takeaways"><h2>Key takeaways</h2><ul>'+"".join(f"<li>{esc(x)}</li>" for x in d["key_takeaways"])+"</ul></aside>") if d.get("key_takeaways") else ""
    rel=site_pages.related_links(LIST.read_text(encoding="utf-8"),cat,d["slug"]) if LIST.exists() else []
    related=('<section id="related" class="related"><h2>Related articles</h2><ul>'+"".join(f'<li><a href="{esc(h)}">{esc(t)}</a></li>' for h,t in rel)+f'</ul><p><a href="/categories/{cslug}.html">More {esc(cat)} guides →</a></p></section>') if rel else ""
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
    article={"@context":"https://schema.org","@type":"Article","headline":title,"description":d["meta_description"],"image":[img],"datePublished":stamp,"dateModified":stamp,"author":{"@type":"Organization","name":"PreventLoss.org Editorial Team","url":BASE+"/about.html"},"publisher":{"@type":"Organization","name":"PreventLoss.org","url":BASE,"logo":{"@type":"ImageObject","url":BASE+"/assets/images/favicon.png","width":500,"height":500}},"mainEntityOfPage":{"@type":"WebPage","@id":canonical},"articleSection":cat,"wordCount":d["word_count"],"inLanguage":"en-US","isAccessibleForFree":True,"keywords":", ".join(txt(x) for x in [d.get("primary_keyword")]+list(d.get("secondary_keywords") or [])[:8] if txt(x)),"timeRequired":f"PT{mins}M","citation":[x["url"] for x in d["sources"]],"speakable":{"@type":"SpeakableSpecification","cssSelector":[".deck",".takeaways"]}}
    crumbs={"@context":"https://schema.org","@type":"BreadcrumbList","itemListElement":[{"@type":"ListItem","position":1,"name":"Home","item":BASE},{"@type":"ListItem","position":2,"name":"Articles","item":BASE+"/articles/"},{"@type":"ListItem","position":3,"name":cat,"item":hub},{"@type":"ListItem","position":4,"name":title,"item":canonical}]}
    kw=", ".join(txt(x) for x in [d.get("primary_keyword")]+list(d.get("secondary_keywords") or [])[:8] if txt(x))
    faq_ld={"@context":"https://schema.org","@type":"FAQPage","mainEntity":[{"@type":"Question","name":txt(x["question"]),"acceptedAnswer":{"@type":"Answer","text":txt(x["answer"])}} for x in d["faqs"]]}
    return f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8">{GA}<meta name="viewport" content="width=device-width,initial-scale=1">
<link rel="icon" type="image/png" href="/assets/images/favicon.png">
<title>{esc(ttag)}</title><meta name="description" content="{esc(d["meta_description"])}"><meta name="keywords" content="{esc(kw)}"><meta name="author" content="PreventLoss.org Editorial Team">
<meta name="robots" content="index, follow, max-image-preview:large, max-snippet:-1, max-video-preview:-1"><meta name="theme-color" content="#0f1117"><link rel="apple-touch-icon" href="/assets/images/apple-touch-icon.png"><link rel="alternate" type="application/rss+xml" title="PreventLoss.org - Latest articles" href="/feed.xml"><link rel="canonical" href="{canonical}">
<meta property="og:type" content="article"><meta property="og:site_name" content="PreventLoss.org"><meta property="og:title" content="{esc(title)}"><meta property="og:description" content="{esc(d["meta_description"])}"><meta property="og:url" content="{canonical}">
<meta property="og:locale" content="en_US"><meta property="og:image" content="{img}"><meta property="og:image:width" content="1200"><meta property="og:image:height" content="630"><meta property="og:image:alt" content="{esc(cat)} - PreventLoss.org"><meta property="article:published_time" content="{stamp}"><meta property="article:modified_time" content="{stamp}"><meta property="article:section" content="{esc(cat)}">{tags}<meta name="twitter:card" content="summary_large_image"><meta name="twitter:image" content="{img}"><meta name="twitter:image:alt" content="{esc(cat)} - PreventLoss.org"><meta name="twitter:title" content="{esc(title)}"><meta name="twitter:description" content="{esc(d["meta_description"])}">
{ld(article)}{ld(crumbs)}{ld(faq_ld)}
<style>
:root{{--bg:#0f1117;--panel:#181c27;--text:#e5e7eb;--muted:#9ca3af;--accent:#60a5fa;--line:#293244}}*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--text);font:16px/1.8 system-ui,-apple-system,Segoe UI,sans-serif}}a{{color:var(--accent)}}.site-nav{{padding:18px max(5vw,20px);border-bottom:1px solid var(--line);display:flex;justify-content:space-between;align-items:center;gap:20px}}.logo{{font-size:1.25rem;font-weight:800;text-decoration:none;color:white}}.logo span{{color:#60a5fa}}.nav-links{{display:flex;gap:22px;list-style:none;margin:0;padding:0}}.nav-links a{{color:var(--muted);text-decoration:none}}.wrap{{max-width:1120px;margin:48px auto;padding:0 22px;display:grid;grid-template-columns:minmax(0,1fr) 260px;gap:44px}}.breadcrumb,.meta,.muted{{color:var(--muted);font-size:.88rem}}.badge{{color:#93c5fd;text-transform:uppercase;letter-spacing:.1em;font-size:.78rem;font-weight:800}}h1{{font-size:clamp(2.1rem,5vw,3.5rem);line-height:1.13;letter-spacing:-.04em;color:#fff;margin:12px 0}}.deck{{font-size:1.15rem;color:#cbd5e1}}.meta{{display:flex;gap:16px;flex-wrap:wrap}}.article-body h2{{font-size:1.65rem;line-height:1.25;color:#fff;margin:48px 0 16px}}.article-body p{{margin:0 0 18px}}.article-body li{{margin:8px 0}}.panel{{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:20px;height:fit-content}}.toc{{position:sticky;top:20px}}.toc h2{{font-size:1rem;margin:0 0 12px;color:#fff}}.toc a{{display:block;font-size:.85rem;padding:5px 0;text-decoration:none;color:var(--muted)}}details{{border-bottom:1px solid var(--line);padding:14px 0}}summary{{cursor:pointer;font-weight:700;color:#fff}}footer{{border-top:1px solid var(--line);padding:28px;text-align:center;color:var(--muted);font-size:.85rem}}@media(max-width:820px){{.wrap{{display:block;margin:28px auto}}.toc{{position:static;margin-bottom:30px}}.nav-links{{gap:12px}}}}.takeaways{{background:var(--panel);border:1px solid var(--line);border-left:4px solid var(--accent);border-radius:12px;padding:18px 22px;margin:24px 0}}.takeaways h2{{font-size:1.05rem;margin:0 0 10px;color:#fff}}.takeaways ul,.related ul{{margin:0;padding-left:20px}}
</style></head><body>
<nav class="site-nav"><a class="logo" href="/">Prevent<span>Loss</span>.org</a><ul class="nav-links"><li><a href="/articles/">Articles</a></li><li><a href="/about.html">About</a></li><li><a href="mailto:contact@preventloss.org">Contact</a></li></ul></nav>
<div class="wrap"><main id="main-content"><header><div class="breadcrumb"><a href="/">Home</a> › <a href="/articles/">Articles</a> › <a href="/categories/{cslug}.html">{esc(cat)}</a></div><div class="badge">{esc(ICONS[cat])} {esc(cat)}</div><h1>{esc(title)}</h1><p class="deck">{esc(d["excerpt"])}</p><div class="meta"><span>Published {today.strftime("%B %d, %Y")}</span><span>{mins} min read</span><span>PreventLoss.org Editorial Team</span></div></header>
{takeaways}<article class="article-body">{intro}{"".join(blocks)}<section id="conclusion"><h2>Conclusion</h2>{"".join(f"<p>{esc(p)}</p>" for p in d["conclusion"])}</section><section id="faqs"><h2>Frequently Asked Questions</h2>{faq}</section>{related}<section id="references"><h2>References and Further Reading</h2><ol>{refs}</ol></section></article></main>
<aside class="panel toc"><h2>In this article</h2><a href="#main-content">Introduction</a>{"".join(f'<a href="#section-{i}">{esc(s["heading"])}</a>' for i,s in enumerate(d["sections"],1))}<a href="#conclusion">Conclusion</a><a href="#faqs">FAQs</a>{'<a href="#related">Related articles</a>' if related else ''}<a href="#references">References</a></aside></div>
<footer>© {today.year} <a href="/">PreventLoss.org</a> — Practical loss prevention and operations guidance.<br><a href="/articles/">Articles</a> · <a href="/about.html">About</a> · <a href="/privacy.html">Privacy</a></footer><script src="/banner.js"></script></body></html>'''

def article_meta(d):
    return (d["slug"],d["title"],d["excerpt"],d["category"],dt.datetime.now(dt.timezone.utc).strftime("%b %Y"),max(5,round(d["word_count"]/220)))

def update_listing(d):
    """Add the card to /articles/ (newest first, among the standard cards)."""
    s=LIST.read_text(encoding="utf-8")
    if f'/articles/{d["slug"]}.html' in s: stop("Listing already contains this URL.",fatal=True)
    try: s=site_pages.insert_listing_card(s,site_pages.listing_card(*article_meta(d)))
    except ValueError as e: stop(str(e),fatal=True)
    LIST.write_text(s,encoding="utf-8")

def update_home(d):
    """Add the card to the homepage 'Recent articles' (max 10). The Featured guide is not touched."""
    s=HOME.read_text(encoding="utf-8")
    try:
        s=site_pages.ensure_home_case_study_style(s)
        s=site_pages.insert_home_card(s,site_pages.home_card(*article_meta(d)),site_pages.MAX_HOME)
    except ValueError as e: stop(str(e),fatal=True)
    HOME.write_text(s,encoding="utf-8")

def refresh_counts():
    """Rewrite the per-category article counts on /articles/ (pills) and the homepage (category cards)."""
    lst=site_pages.refresh_listing_counts(LIST.read_text(encoding="utf-8"))
    LIST.write_text(lst,encoding="utf-8")
    _,counts=site_pages.listing_counts(lst)
    home=site_pages.ensure_home_case_study_card(HOME.read_text(encoding="utf-8"))
    HOME.write_text(site_pages.refresh_home_counts(home,counts),encoding="utf-8")

def touch_lastmod(text,loc,today):
    """Set <lastmod> of one existing sitemap entry, leaving everything else untouched."""
    return re.sub(r"(<loc>"+re.escape(loc)+r"</loc>\s*<lastmod>)[^<]*(</lastmod>)",lambda m:m.group(1)+today+m.group(2),text,count=1)

def update_sitemap(d):
    """Insert one <url> entry as plain text so existing comments and formatting are preserved."""
    text=MAP.read_text(encoding="utf-8")
    target=f'{BASE}/articles/{d["slug"]}.html'
    if f"<loc>{target}</loc>" in text: stop("URL already exists in sitemap.",fatal=True)
    if "</urlset>" not in text: stop("sitemap.xml has no closing </urlset> tag.",fatal=True)
    today=dt.datetime.now(dt.timezone.utc).date().isoformat()
    entry=f"  <url>\n    <loc>{target}</loc>\n    <lastmod>{today}</lastmod>\n    <changefreq>monthly</changefreq>\n    <priority>0.8</priority>\n  </url>\n\n"
    text=text.replace("</urlset>",entry+"</urlset>",1)
    text=touch_lastmod(text,f"{BASE}/articles/",today)  # the articles hub changes with every new article
    MAP.write_text(text,encoding="utf-8")
    ET.fromstring(MAP.read_text(encoding="utf-8"))  # raises if the result is not well-formed XML

SCHEMA='''{"title":"35-85 chars","slug":"lowercase-hyphenated","category":"exact roadmap category","primary_keyword":"...","secondary_keywords":["..."],"meta_description":"120-165 chars","excerpt":"80-220 chars","key_takeaways":["3-5 one-sentence takeaways that directly answer the topic question"],"introduction":["paragraph","paragraph"],"sections":[{"heading":"...","paragraphs":["...","..."],"bullets":["..."],"source_ids":[1]}],"faqs":[{"question":"...","answer":"..."}],"conclusion":["..."],"sources":[{"id":"exact catalog id","name":"exact catalog name","url":"exact catalog URL","supports":"brief explanation of how this source supports the article"}],"editorial_review":{"score":8,"unsupported_claims_removed":true,"original_angle":"...","target_reader":"..."}}'''
MAX_TOPICS=int(os.getenv("EDITORIAL_MAX_TOPICS","3"))
ATTEMPTS_PER_TOPIC=int(os.getenv("EDITORIAL_ATTEMPTS_PER_TOPIC","2"))
PUBLISHED=ROOT/"editorial/published.json"


def load_published():
    if not PUBLISHED.exists(): return []
    try: data=json.loads(PUBLISHED.read_text(encoding="utf-8"))
    except ValueError as e: stop(f"editorial/published.json is not valid JSON: {e}",fatal=True)
    items=data.get("covered") if isinstance(data,dict) else None
    if not isinstance(items,list): stop("editorial/published.json must look like {\"covered\": [...]}.",fatal=True)
    return items

def record_published(published,topic,d):
    published.append({"category":topic["category"],"topic":topic["topic"],"slug":d["slug"],"date":dt.datetime.now(dt.timezone.utc).date().isoformat()})
    PUBLISHED.write_text(json.dumps({"covered":published},indent=2,ensure_ascii=False)+"\n",encoding="utf-8")

def next_topics(roadmap,published,limit=3):
    """Roadmap topics not yet published, rotating through the least-published category first."""
    if not isinstance(roadmap,list): stop("editorial/topics.json must be a list.",fatal=True)
    done={txt(x.get("topic")).lower() for x in published if isinstance(x,dict)}
    counts={}
    for x in published:
        if isinstance(x,dict): counts[x.get("category")]=counts.get(x.get("category"),0)+1
    pending=[(counts.get(t.get("category"),0),i,t) for i,t in enumerate(roadmap)
             if isinstance(t,dict) and txt(t.get("topic")) and t.get("category") in CATS and txt(t["topic"]).lower() not in done]
    if not pending:
        stop("The editorial roadmap is exhausted. Add new topics to editorial/topics.json.",fatal=True)
    pending.sort(key=lambda x:(x[0],x[1]))
    return [t for _,_,t in pending[:limit]]

def build_prompt(topic,titles,pool,feedback=None):
    today=dt.datetime.now(dt.timezone.utc).date()
    revision=(f"\nREVISION REQUIRED: your previous draft was rejected by the automated quality gate: {feedback}\nWrite a complete new draft that fixes exactly this problem and still satisfies every other rule.\n" if feedback else "")
    case=("\nThis is a HYPOTHETICAL case study. Say so clearly in the title or first paragraph, never present it as a real company or real event, and invent no figures presented as facts.\n" if topic["category"]=="Real Case Study" else "")
    return (f"Write one publish-ready evergreen PreventLoss.org article. Today: {today}.\n"
        f"TOPIC: {topic['topic']}\nCATEGORY (use exactly this value): {topic['category']}\nANGLE: {topic.get('angle','')}\n"
        f"EXISTING TITLES (do not duplicate): {json.dumps(titles[-250:],ensure_ascii=False)}\n"
        "AUDIENCE: US retailers, warehouse/DC managers, inventory controllers, procurement leaders and internal auditors.\n"
        "LENGTH: 1,400-2,000 useful body words (hard minimum 1,100). Open the introduction with a direct one-or-two sentence answer to the topic's main question, then give context. Provide 3-5 self-contained key_takeaways (one sentence each, 40-240 characters) that an answer engine could quote on their own. Include 6-10 distinct H2 sections (aim for 8), each with at least two substantive paragraphs, at least 3 useful FAQs, and a concise conclusion. Use US English. Explain ownership, evidence, exceptions and follow-up. No filler, keyword stuffing, fabricated statistics/laws/quotes/cases or personal experience. Label hypothetical examples clearly."+case+
        "\nFORMAT LIMITS: title 35-85 characters; meta_description 120-165 characters; excerpt 80-220 characters; slug lowercase-hyphenated.\n"
        "SOURCES - STRICT RULE: choose at least 3 distinct sources ONLY from the approved list below. Copy each selected source's id, name and url exactly; never invent, shorten or alter a URL. Do not cite a source for a claim it does not support. The FTC mail-order source applies only to covered mail/internet/telephone orders; NIST applies to ICT/cyber supplier risk; FDA traceability sources apply only to covered food contexts. Every selected source must be cited by at least one section through source_ids, and every section must cite at least one source. source_ids are 1-based positions in the sources array you return.\n"
        f"APPROVED SOURCES FOR THIS CATEGORY: {json.dumps(pool,ensure_ascii=False)}\n"
        f"Return JSON only, no Markdown, with exactly these fields:\n{SCHEMA}\n"
        "Self-review score must be 8/10 or higher. Never claim live keyword volume research."+revision)

def check_html(page):
    blocks=re.findall(r'<script type="application/ld\+json">(.*?)</script>',page,re.S)
    if len(blocks)<3: stop("Generated page is missing structured data.")
    for b in blocks:
        try: json.loads(b)
        except ValueError as e: stop(f"Generated structured data is not valid JSON: {e}")
    if page.count("<h1>")!=1: stop("Generated page must contain exactly one H1.")

def publish_article(d,topic,published):
    """Write the article and every page/file that must change with it; undo everything if any step fails."""
    path=ART/(d["slug"]+".html")
    if path.exists(): stop("Article file already exists.")
    tracked=[LIST,HOME,MAP,PUBLISHED,ROOT/"feed.xml",ROOT/"llms.txt"]+[ROOT/"categories"/(s.lower()+".html") for s in site_pages.LIST_SLUG.values()]
    snap={p:(p.read_bytes() if p.exists() else None) for p in tracked}
    try:
        page=generate_html(d); check_html(page)
        path.write_text(page,encoding="utf-8")
        update_listing(d); update_home(d); refresh_counts(); update_sitemap(d); record_published(published,topic,d)
        build_discovery.build_all()
    except BaseException:
        for p,b in snap.items():
            if b is None: p.unlink(missing_ok=True)
            else: p.write_bytes(b)
        path.unlink(missing_ok=True)
        raise
    return path

def write_summary(lines):
    target=os.getenv("GITHUB_STEP_SUMMARY")
    if target:
        with open(target,"a",encoding="utf-8") as f: f.write("\n".join(lines)+"\n")

def main():
    roadmap=json.loads(TOPICS.read_text(encoding="utf-8"))
    published=load_published()
    titles=[html.unescape(x) for x in re.findall(r'data-title="([^"]+)"',LIST.read_text(encoding="utf-8"),re.I)]
    slugs={p.name for p in ART.glob("*.html") if p.name!="index.html"}
    catalog=load_source_catalog()
    pools=eligible_sources_by_category(catalog)
    failures=[]
    try:
        candidates=next_topics(roadmap,published,MAX_TOPICS)
        for topic in candidates:
            pool=pools.get(topic["category"],[])
            if len(pool)<3:
                failures.append(f"{topic['topic']}: fewer than three approved sources for {topic['category']}"); continue
            feedback=None
            for attempt in range(1,ATTEMPTS_PER_TOPIC+1):
                print(f"Topic: {topic['topic']} [{topic['category']}] - attempt {attempt}/{ATTEMPTS_PER_TOPIC} with {MODEL}",flush=True)
                try:
                    data=api(build_prompt(topic,titles,pool,feedback))
                    if isinstance(data,dict): data["category"]=topic["category"]
                    d=validate(data,titles,slugs,catalog)
                    path=publish_article(d,topic,published)
                except QualityGateError as e:
                    if e.fatal: raise
                    feedback=e.msg; failures.append(f"{topic['topic']} (attempt {attempt}): {e.msg}"); continue
                except Exception as e:
                    import traceback; traceback.print_exc()
                    feedback=f"internal error {type(e).__name__}: {e}"; failures.append(f"{topic['topic']} (attempt {attempt}): {feedback}"); continue
                print(f"Ready to commit: {path.name}; {d['word_count']} body words.")
                write_summary([f"### Published: {d['title']}",f"- Category: {topic['category']}",f"- URL: {BASE}/articles/{d['slug']}.html",f"- Body words: {d['word_count']}",f"- Model: {MODEL}"])
                return
        stop("No article passed the quality gates after "+str(len(failures))+" attempt(s). Nothing was published.")
    except QualityGateError as e:
        write_summary(["### Nothing published","","**Reason:** "+e.msg,""]+(["**Rejected drafts:**"]+[f"- {x}" for x in failures] if failures else []))
        raise

if __name__=="__main__":
    if "--refresh-pages" in sys.argv: refresh_counts(); print("Category counts refreshed.")
    else: main()
