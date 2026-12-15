# PreventLoss.org daily editorial publishing

## Schedule
The GitHub Actions workflow runs daily at **8:30 PM India Standard Time** (30 15 * * * UTC). GitHub scheduled jobs can start a little later than the exact minute. You can also run it manually from Actions → Daily PreventLoss Editorial Publishing → Run workflow.

## One-time Gemini setup (free tier only)
1. Open Google AI Studio: https://aistudio.google.com/apikey
2. Create an API key for a project that remains on Google's **Free** usage tier.
3. Do not link a billing account or enable paid billing for this project.
4. In this GitHub repository, open Settings → Secrets and variables → Actions → New repository secret.
5. Name the secret exactly GEMINI_API_KEY and paste the key as its value.
6. Save it. Never put the key in source code, an issue, or a chat message.

The workflow calls only the configured Gemini model and has no paid-provider fallback. If the free quota is unavailable, the run fails without publishing. Google's model availability, quotas, and free-tier terms can change; verify the current project limits in AI Studio.

## What the automation does
- Chooses from a curated PreventLoss editorial roadmap across the site's existing categories.
- Generates a structured article with a search intent, primary keyword, supporting keywords, FAQs and references.
- Checks article length, title and description lengths, section structure, FAQ count, editorial self-review, source domains and source URLs.
- Rejects duplicate slugs/titles and fails closed when quality checks do not pass.
- Creates an HTML article with canonical, Open Graph, Article and BreadcrumbList structured data.
- Adds the article to articles/index.html and sitemap.xml.
- Commits the generated article, article listing and sitemap to main, then deploys the updated site directly from this workflow. This direct deployment is intentional because pushes made with GITHUB_TOKEN do not trigger other workflows.

## Editorial safeguards and limitations
- The generator is designed for evergreen, practical guidance. It does not claim to have performed live keyword-volume research or live web research.
- External references are required to pass URL checks, but a reachable URL is not proof that every claim is correct. Review important claims and references periodically.
- The model is instructed not to invent statistics, legal requirements, quotations, named case studies or first-person experience. Hypothetical examples must be labelled as hypothetical.
- A passing automated check is not a guarantee of ranking, accuracy or originality. Review the first few generated articles and adjust the editorial roadmap as needed.
- A daily schedule is an attempt, not a guarantee: GitHub schedule delays, API quota limits or quality-gate failures can skip a day. It will not publish weak content just to meet a quota.

## Troubleshooting
Open Actions → Daily PreventLoss Editorial Publishing and inspect the failed run logs. Common causes are a missing or invalid secret, Gemini free-tier quota exhaustion, an unavailable model, unreachable references, or an article failing the quality gate.
