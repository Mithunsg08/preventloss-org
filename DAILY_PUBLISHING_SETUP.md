# PreventLoss.org daily editorial publishing

## Schedule
The GitHub Actions workflow runs **three times a day** (IST): **6:00 AM** (`30 0 * * *` UTC), **2:30 PM** (`0 9 * * *` UTC) and **8:30 PM** (`0 15 * * *` UTC). GitHub scheduled jobs can start a little later than the exact minute. You can also run it manually from Actions → Daily PreventLoss Editorial Publishing → Run workflow.

## One-time Gemini setup (free tier only)
1. Open Google AI Studio: https://aistudio.google.com/apikey
2. Create an API key for a project that remains on Google's **Free** usage tier.
3. Do not link a billing account or enable paid billing for this project.
4. In this GitHub repository, open Settings → Secrets and variables → Actions → New repository secret.
5. Name the secret exactly GEMINI_API_KEY and paste the key as its value.
6. Save it. Never put the key in source code, an issue, or a chat message.

The workflow calls only the configured Gemini model and has no paid-provider fallback. If the free quota is unavailable, the run fails without publishing. Google's model availability, quotas, and free-tier terms can change; verify the current project limits in AI Studio.

## What the automation does
- Picks the next unpublished topic from `editorial/topics.json`, rotating through the least-published category first. Published topics are recorded in `editorial/published.json`; add new topics to the roadmap when it runs out.
- Generates a structured article with a search intent, primary keyword, supporting keywords, FAQs and references.
- Checks article length, title and description lengths, section structure, FAQ count, editorial self-review, source domains and source URLs.
- Rejects duplicate slugs/titles. If a draft fails a quality gate, the exact reason is sent back to Gemini for one revision, then the next topic is tried (up to 3 topics x 2 attempts). If nothing passes, nothing is published.
- If any file write fails, every change is rolled back so the repository is never left half-updated.
- Creates an HTML article with canonical, Open Graph, Article and BreadcrumbList structured data.
- Adds the article to articles/index.html and sitemap.xml.
- Commits the article, listing, sitemap and `editorial/published.json` to main, then starts `deploy.yml` explicitly (pushes made with GITHUB_TOKEN do not trigger other workflows). That deploy publishes to GitHub Pages and submits the sitemap to IndexNow.

## Editorial safeguards and limitations
- The generator is designed for evergreen, practical guidance. It does not claim to have performed live keyword-volume research or live web research.
- External references are required to pass URL checks, but a reachable URL is not proof that every claim is correct. Review important claims and references periodically.
- The model is instructed not to invent statistics, legal requirements, quotations, named case studies or first-person experience. Hypothetical examples must be labelled as hypothetical.
- A passing automated check is not a guarantee of ranking, accuracy or originality. Review the first few generated articles and adjust the editorial roadmap as needed.
- A daily schedule is an attempt, not a guarantee: GitHub schedule delays, API quota limits or quality-gate failures can skip a day. It will not publish weak content just to meet a quota.

## Troubleshooting
Open the failed run: the **Summary** page lists why nothing was published and every rejected draft. The log shows each `QUALITY GATE FAILED:` reason, and the `editorial-debug` artifact holds the last raw Gemini response (kept 7 days). Common causes are a missing or invalid secret, Gemini free-tier quota exhaustion, an unavailable model, unreachable references, or an article failing the quality gate.


## Model settings
`GEMINI_MODEL` (primary) and `GEMINI_FALLBACK_MODELS` (comma-separated, tried only if the primary model is unavailable) are set in `.github/workflows/daily-publish.yml`. Google retires models regularly, so update them if a run reports that no configured model is available.

## How the site is built
- **Content:** `content/articles.json` lists every article; `content/articles/<slug>.json` holds the body of each automated article; `content/pages/` holds the privacy and terms text.
- **Generator:** `python scripts/sitegen.py` renders the homepage, articles page, topic pages, About, legal pages, 404, new article pages, `feed.xml`, `llms.txt` and `sitemap.xml` from that content. It runs on every publish and is safe to run by hand.
- **Design:** `assets/css/site.css` and `assets/js/site.js` (taste-skill palette: bone, chocolate and one green; Newsreader and Hanken Grotesk). The 45 hand-made articles keep their own content and components and get the shared header, footer and colours from `assets/css/legacy.css` via `scripts/legacy.py`.
- **Per publish:** the new article page, the article list, the topic page, the homepage (newest 10 in "The latest guides"; the featured guide stays), feed, `llms.txt`, sitemap and `editorial/published.json` change together, or nothing changes.
- **Voice checks:** a draft is rejected and rewritten if it uses stock AI phrases ("delve", "in today's fast-paced world", "it is important to note"...), claims personal experience, or overuses em dashes.
- **Search and AI answers:** canonical host `https://preventloss.org`, social images in `assets/images/og/`, Article / FAQ / Breadcrumb schema, "Key takeaways" and citations on new articles, `robots.txt` that welcomes search and AI crawlers.
To block AI *training* crawlers while staying visible in AI search, remove `GPTBot`, `ClaudeBot`, `Google-Extended` and `Applebot-Extended` from the allow group in `robots.txt`.
