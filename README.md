# Daily Brief

A personal morning newspaper that takes about ten minutes to read. It has a front page, a few short sections and three groups of papers, and it ends with “That’s it for today”. Every item shows where it came from, when it was published and why it was chosen.

![Screenshot of the front page](docs/screenshot.png)
<!-- Screenshot placeholder: replace docs/screenshot.png with a current screenshot. -->

**Demo:** https://YOUR-USER.github.io/daily-brief/ *(replace with your Pages URL)*

- No backend, database, LLM, API keys, tracking or cookies.
- A Python script writes one JSON file per day. A static page renders it.
- GitHub Actions builds the edition each morning and publishes it on GitHub Pages.

## How it works

```mermaid
flowchart LR
    cfg[config.yaml<br/>+ JSON Schema] --> fetcher
    subgraph Actions["GitHub Actions, daily ~05:41 Berlin"]
        fetcher["python -m dailybrief build<br/>fetch · dedupe · rank"]
    end
    feeds[RSS / Atom feeds] --> fetcher
    apis[arXiv · Hugging Face ·<br/>Hacker News · Semantic Scholar] --> fetcher
    fetcher -->|editions/YYYY-MM-DD.json<br/>candidates/ · index.json · status.json| data[(data branch)]
    data --> pages[GitHub Pages]
    site[site/: HTML · CSS · JS] --> pages
    pages --> reader((You))
```

| Path | What it is |
|---|---|
| `config.yaml` | Every adjustable value: sources, sections, limits, windows, queries, keywords, HTTP settings |
| `config.schema.json` | JSON Schema for the config, used by the fetcher, CI and the settings page. Every setting has a title, an explanation and (where sensible) a default, and the settings form is built from it |
| `dailybrief/` | The fetcher: `feeds.py` (RSS, Hacker News), `papers.py`, `select.py` (dedupe and ranking), `edition.py` (archive files), `http.py` |
| `site/` | Plain HTML, CSS and JavaScript, self-hosted fonts, no build step: the edition with a calendar (`index.html`), `search.html`, `saved.html`, `left-out.html` (“What was left out”), `sources.html` (“Sources & method”) and `settings.html` (the control room). `js/configtools.js` holds the settings logic without any DOM, so the tests can run it in Node |
| `tests/` | pytest tests with synthetic fixtures. `test_settings_logic.py` runs the settings page's JavaScript in Node and checks that it agrees with the fetcher |
| `.github/workflows/edition.yml` | Daily (and manual) edition build, commit to `data`, deploy |
| `.github/workflows/ci.yml` | Lint, test, validate config, test-fetch changed sources, redeploy on push |

The `data` branch holds the archive: `editions/` (one frozen file per day), `candidates/` (everything that was considered, kept 14 days), `search/` (one search file per month, so the browser loads only the months a search needs), `index.json` and `status.json`. At deploy time `config.yaml` is exported to `site/config.json` (with the schema) for the Sources & method and settings pages. A push to `main` only tests and redeploys. It never creates or changes an edition.

## Run it locally

Requires Python 3.12. Node.js is optional: without it, the tests for the settings page's JavaScript are skipped.

```sh
python -m venv .venv
.venv/bin/pip install -r requirements-dev.txt      # Windows: .venv\Scripts\pip
.venv/bin/python -m dailybrief build --data site/data
.venv/bin/python -m dailybrief export-config --out site
python -m http.server 8000 --directory site
```

Open http://localhost:8000. Other commands:

```sh
python -m dailybrief validate                       # check config.yaml against the schema
python -m dailybrief check-sources --ids heise      # test-fetch sources
python -m dailybrief build --data site/data --force # rebuild today's edition (adds a dated note)
ruff check . && pytest
```

`site/data/` is git-ignored; on GitHub it is the `data` branch.

## Change settings

Open **Settings** on the site. Every value in `config.yaml` has a form field with a short explanation and its default. You can add, edit, reorder, disable and remove sources, sections, arXiv queries and keywords. The page shows problems next to the field, lists your unsaved changes and shows how the longest possible edition's skim time changes. The keyword tester shows which headlines of the last 14 days a keyword would boost or mute.

Your draft stays in your browser (localStorage) until you save it or discard it. To save:

1. Click **Copy config**. This is disabled while there are problems.
2. Follow the link to `config.yaml` on GitHub, replace its contents, and commit.
3. CI validates the config and test-fetches new or edited sources. Changes apply from the next edition.

The page never asks for a GitHub token. Saving is always a commit you make yourself. The copied file's comments come from the schema's descriptions. Theme and text size are separate: they save instantly and live only in your browser.

## Add a source

Use **Settings → Sources → Add source**, or edit `config.yaml` by hand:

1. Find the publisher's **official** RSS/Atom feed. Look for `<link rel="alternate" type="application/rss+xml">` in the page source or the site's RSS page. Never use HTML scraping or third-party feed generators.
2. Read the publisher's terms. Set `teaser_allowed: true` only if they allow showing and storing the feed's teaser.
3. Add an entry under `sources` in `config.yaml`:

   ```yaml
   - id: example-news            # lowercase, unique
     name: Example News
     website: https://news.example.com
     url: https://news.example.com/rss.xml
     type: rss
     section: tech               # one of the section ids
     language: en
     max_items: 30
     enabled: true
     paywall: free               # free | partial | hard | unknown
     teaser_allowed: false
     owner: Example Media Ltd
     funding: commercial_ads_subscriptions   # or unknown
   ```

4. Run `python -m dailybrief validate` and `python -m dailybrief check-sources --ids example-news`, then commit. CI validates the config and test-fetches the new source. A source that fails is left out of the edition and listed as failed until it works again.

## Design decisions

- **Transparency first.** Every item shows source, full Berlin date and time, language, paywall status and the selection reason, directly under the headline. Each edition also shows when it was built, which sources failed, a link to its raw JSON and the config commit it used.
- **Several sources show reach, not truth.** Stories covered by more outlets rank higher, but outlets often reuse the same agency report. The lead story lists each outlet's own headline so you can compare them.
- **Headline from the first-listed source.** When several outlets cover a story, the headline comes from the source listed first in `config.yaml`. The others become “Also covered by” links.
- **Frozen editions.** A published edition never changes, except through a manual run with `force`. The edition then shows a dated note of what changed. Missing days stay missing.
- **Settings without a backend.** The settings page writes YAML for you to commit; it never talks to GitHub. Because its validator, YAML writer and keyword matcher are reimplemented in JavaScript, the tests run them in Node against the Python versions: the same configs must be accepted or rejected, the YAML must load back unchanged, and keywords must match the same headlines.
- **Saved items stay in your browser.** Starred items are kept in localStorage with their metadata, so the Saved page works offline. Export and import use a plain JSON file.
- **Owner and funding need evidence.** Each source links the page that supports its owner and funding entry. Where no page could be read, it says “unknown”.
- **Minimal stored text.** Only title, link, source, time and language are stored, plus a teaser of up to 200 characters where the publisher allows it. No full text, no images.
- **Untrusted input.** Feed text is rendered with `textContent`, and only `http(s)` links become clickable.
- **Schedule.** Runs at 03:41 and 04:41 UTC, avoiding the top of the hour, so the edition is ready before 07:00 in Berlin in summer and winter even with GitHub's scheduling delays. The second run does nothing if the first succeeded.
- **Look.** A calm broadsheet: Newsreader for headlines and IBM Plex Sans for metadata, both self-hosted. Thin rules instead of cards, and a dark mode with its own palette.

## Limitations

- Duplicate detection compares headline words. It doesn't match the same story across languages, and can rarely merge two unrelated headlines that share several words.
- Paper scores (Hugging Face upvotes, Hacker News points, citations per month) measure attention on one platform. They don't measure quality, and arXiv papers are preprints that may not be peer reviewed.
- Semantic Scholar's keyless API shares a rate limit with every keyless user, so “Rising in CS” is sometimes skipped. The edition says so when it is.
- Owner and funding come from the publishers' own pages or Wikipedia, checked in December 2026. Ownership changes (The Verge and TechCrunch both changed owner recently), so the evidence links are worth rechecking now and then.
- The settings page validates a subset of JSON Schema: exactly the keywords `config.schema.json` uses. A test fails if the schema starts using another.
- The keyword tester searches only headlines and teasers, because feed summaries are not stored. The fetcher also checks summaries, so it may match a few more items.
- Search is a plain substring search in the browser. It is fast for years of editions, but it does not rank results or handle typos.
- **GitHub disables scheduled workflows after 60 days without repository activity.** If editions stop appearing, open *Actions → Edition* and click **Enable workflow**. Any commit to the repository also resets the timer.

## License

Code: MIT (see [LICENSE](LICENSE)). Fonts: SIL Open Font License 1.1. Headlines and teasers belong to their publishers.
