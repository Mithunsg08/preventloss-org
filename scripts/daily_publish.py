#!/usr/bin/env python3
"""Generate, validate and publish one evidence-linked PreventLoss article."""
import datetime as dt, html, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parent))
import sitegen

ROOT=Path(__file__).resolve().parents[1]
BASE="https://preventloss.org"
MODEL=os.getenv("GEMINI_MODEL","gemini-3.5-flash-lite")
KEY=os.getenv("GEMINI_API_KEY","")
ART=ROOT/"articles"
TOPICS=ROOT/"editorial/topics.json"
CATS={"Loss Prevention":"loss-prevention","Inventory Management":"inventory-management","Procurement":"procurement","Internal Audit":"internal-audit","Cost Control":"cost-control","Operations Excellence":"operations-excellence","Real Case Study":"real-case-study"}
CATEGORY_SOURCE_TOPICS={"Loss Prevention":"loss-prevention","Inventory Management":"inventory","Procurement":"procurement","Internal Audit":"internal-audit","Cost Control":"cost-control","Operations Excellence":"operations","Real Case Study":None}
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

class ModelBusy(Exception):
    """The model kept answering 'overloaded' (429/5xx) after patient retries; try the next model."""

START=time.time()
DEADLINE_SECONDS=int(os.getenv("EDITORIAL_DEADLINE_SECONDS","780"))  # the job has 20 minutes; stop starting new attempts after 13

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
    base=min(90,20*(3**(attempt-1)))                      # 20s, 60s: demand spikes need patience, not hammering
    try: return min(90,max(base,int(retry_after))) if retry_after else base
    except (TypeError,ValueError): return base

def call_gemini(prompt,model):
    url=f"https://generativelanguage.googleapis.com/v1beta/models/{urllib.parse.quote(model,safe='.-_')}:generateContent"
    body={"systemInstruction":{"parts":[{"text":SYSTEM_PROMPT}]},
          "contents":[{"role":"user","parts":[{"text":prompt}]}],
          "generationConfig":{"responseMimeType":"application/json","maxOutputTokens":16000}}
    data=json.dumps(body).encode()
    max_attempts=3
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
            if e.code not in {429,500,502,503,504}:
                stop(f"Gemini API request failed: HTTP {e.code}: {detail}")
            if attempt==max_attempts:
                raise ModelBusy(f"{model}: HTTP {e.code}: {detail[:160]}")
            delay=retry_delay(attempt,e.headers.get("Retry-After",""))
            print(f"Gemini returned HTTP {e.code} ({detail[:120]}); retrying in {delay}s (attempt {attempt}/{max_attempts}).",flush=True)
            time.sleep(delay)
        except (urllib.error.URLError,TimeoutError,ConnectionError) as e:
            if attempt==max_attempts:
                raise ModelBusy(f"{model}: network error: {e}")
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
        if time.time()-START>DEADLINE_SECONDS:
            stop("Out of time for this run (Gemini stayed busy). The next scheduled trigger will try again.",fatal=True)
        try:
            result=call_gemini(prompt,model)
        except (ModelUnavailable,ModelBusy) as e:
            print(f"Model not usable right now, trying the next one: {e}",flush=True); last=e; continue
        debug_save("last_response.json",result)
        text,finish=extract_text(result)
        print(f"Gemini model {model} finished ({finish}); {len(text)} characters.",flush=True)
        return parse_model_json(text,finish)
    stop(f"No configured Gemini model could answer ({last}).",fatal=isinstance(last,ModelUnavailable))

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

def normalize_citations(d):
    """Tidy source references (1-based numbers, numeric strings or a listed source's id). Impossible references are dropped; no citation is invented.
    Listed sources that no section cites stay in the Sources list as further reading."""
    n=len(d["sources"]); by_id={str(x.get("id")):i for i,x in enumerate(d["sources"],1) if isinstance(x,dict)}
    for sec in d["sections"]:
        ids=[]
        for r in sec.get("source_ids") or []:
            if isinstance(r,str) and r.strip() in by_id: r=by_id[r.strip()]
            try: r=int(r)
            except (TypeError,ValueError): continue
            if 1<=r<=n and r not in ids: ids.append(r)
        sec["source_ids"]=ids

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
    vp=voice_problems(d)
    if vp: stop("The draft reads as machine-written: "+"; ".join(vp)+".")
    wc=words(d["introduction"])+words(d["sections"])+words(d["conclusion"])
    if not 900<=wc<=2600: stop(f"Body length {wc} words; required 900–2,600.")
    normalize_citations(d)
    if len(d["sources"])<3: stop("List at least three different sources from the approved list.")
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
    if len(used_refs)<2:
        stop("Sections must cite at least two different listed sources between them.")
    d["word_count"]=wc
    return d

VOICE_PHRASES=["delve","in today's fast-paced","in today's world","ever-evolving","it is important to note","it's important to note","it is worth noting","it's worth noting",
 "navigate the complexities","unlock the","game-changer","game changer","tapestry","testament to","in conclusion","in summary","at the end of the day","cutting-edge",
 "state-of-the-art","paradigm shift","synergy","seamless","holistic approach","dive into","deep dive","a myriad of","plethora","crucial role","pivotal role","embark on",
 "landscape of","rapidly evolving","stands as a","serves as a reminder","look no further"]
FIRST_PERSON=re.compile(r"\b(in my experience|i have seen|i've seen|i once|i worked|we saw at|when i worked|my team and i|i recall)\b",re.I)

def article_text(d):
    parts=list(d.get("key_takeaways") or [])+list(d["introduction"])+list(d["conclusion"])
    for sec in d["sections"]: parts+=list(sec["paragraphs"])+list(sec.get("bullets") or [])
    parts+=[f["answer"] for f in d["faqs"]]
    return " ".join(str(x) for x in parts)

def voice_problems(d):
    """Stock AI phrasing and invented first-person experience make a draft read as machine-written: reject and ask for a rewrite."""
    text=article_text(d); low=text.lower(); found=[ph for ph in VOICE_PHRASES if ph in low]
    found+=[m.group(0) for m in re.finditer(r"\bleverag(?:e|es|ed|ing)\b",text,re.I)][:1]
    out=[]
    if found: out.append("remove stock phrases ("+", ".join(sorted(set(found))[:6])+") and say it plainly")
    if FIRST_PERSON.search(text): out.append("do not claim personal experience ('I have seen', 'in my experience'); write as a guide, not a memoir")
    if text.count("\u2014")>6: out.append("use fewer em dashes (at most six in the whole article); use commas and full stops")
    return out

def article_record(d,topic):
    today=dt.datetime.now(dt.timezone.utc).date().isoformat()
    return {"slug":d["slug"],"title":d["title"],"description":d["meta_description"],"excerpt":d["excerpt"],"category":sitegen.NAMES_TO_SLUG[topic["category"].lower()],
            "published":today,"modified":today,"minutes":max(4,round(d["word_count"]/220)),"featured":False,"legacy":False}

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
        "LENGTH: 1,400-2,000 useful body words (hard minimum 900). Open the introduction with a direct one-or-two sentence answer to the topic's main question, then give context. Write like a practitioner explaining a problem to a colleague: plain words, concrete detail, varied sentence length, the occasional short sentence, and examples with ordinary numbers that are clearly hypothetical. Never use stock phrases such as 'delve', 'in today's fast-paced world', 'it is important to note', 'game-changer', 'leverage' or 'in conclusion', never claim personal experience ('I have seen', 'in my experience'), and use em dashes sparingly. Provide 3-5 self-contained key_takeaways (one sentence each, 40-240 characters) that an answer engine could quote on their own. Include 6-10 distinct H2 sections (aim for 8), each with at least two substantive paragraphs, at least 3 useful FAQs, and a concise conclusion. Use US English. Explain ownership, evidence, exceptions and follow-up. No filler, keyword stuffing, fabricated statistics/laws/quotes/cases or personal experience. Label hypothetical examples clearly."+case+
        "\nFORMAT LIMITS: title 35-85 characters; meta_description 120-165 characters; excerpt 80-220 characters; slug lowercase-hyphenated.\n"
        "SOURCES - STRICT RULE: choose at least 3 distinct sources ONLY from the approved list below. Copy each selected source's id, name and url exactly; never invent, shorten or alter a URL. Do not cite a source for a claim it does not support. The FTC mail-order source applies only to covered mail/internet/telephone orders; NIST applies to ICT/cyber supplier risk; FDA traceability sources apply only to covered food contexts. Every selected source must be cited by at least one section through source_ids, and every section must cite at least one source. source_ids are 1-based positions in the sources array you return.\n"
        f"APPROVED SOURCES FOR THIS CATEGORY: {json.dumps(pool,ensure_ascii=False)}\n"
        f"Return JSON only, no Markdown, with exactly these fields:\n{SCHEMA}\n"
        "Self-review score must be 8/10 or higher. Never claim live keyword volume research."+revision)

def check_page(page):
    blocks=re.findall(r'<script type="application/ld\+json">(.*?)</script>',page,re.S)
    if len(blocks)<3: stop("Generated page is missing structured data.")
    for b in blocks:
        try: json.loads(b)
        except ValueError as e: stop(f"Generated structured data is not valid JSON: {e}")
    if page.count("<h1")!=1: stop("Generated page must contain exactly one H1.")

def publish_article(d,topic,published):
    """Render the article and every page that lists it, then write them together; undo everything if a write fails."""
    path=ART/(d["slug"]+".html")
    if path.exists(): stop("Article file already exists.")
    arts=sitegen.load_articles(); rec=article_record(d,topic)
    if any(a["slug"]==rec["slug"] for a in arts): stop("An article with this slug is already listed.",fatal=True)
    bodies=sitegen.load_bodies(arts); bodies[rec["slug"]]=d
    out=sitegen.render_site(arts+[rec],bodies)          # pure: nothing is written if this raises
    check_page(out[f"articles/{rec['slug']}.html"])
    index_file=ROOT/"content/articles.json"; body_file=ROOT/"content/articles"/(rec["slug"]+".json")
    targets=[ROOT/r for r in out]+[index_file,body_file,PUBLISHED]
    snap={t:(t.read_bytes() if t.exists() else None) for t in targets}
    try:
        body_file.parent.mkdir(parents=True,exist_ok=True)
        body_file.write_text(json.dumps(d,indent=1,ensure_ascii=False)+"\n",encoding="utf-8")
        index_file.write_text(json.dumps(sorted(arts+[rec],key=lambda a:(a["published"],a["slug"]),reverse=True),indent=1,ensure_ascii=False)+"\n",encoding="utf-8")
        sitegen.write_all(out); record_published(published,topic,d)
    except BaseException:
        for t,b in snap.items():
            if b is None: t.unlink(missing_ok=True)
            else: t.write_bytes(b)
        raise
    return path

def write_summary(lines):
    target=os.getenv("GITHUB_STEP_SUMMARY")
    if target:
        with open(target,"a",encoding="utf-8") as f: f.write("\n".join(lines)+"\n")

def main():
    roadmap=json.loads(TOPICS.read_text(encoding="utf-8"))
    published=load_published()
    titles=[a["title"] for a in sitegen.load_articles()]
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
    if "--render" in sys.argv: sitegen.main()
    else: main()
