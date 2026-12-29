/* Daily Brief: Sources & method. Built from config.json (exported from config.yaml) and data/status.json. */
"use strict";

let FUNDING = {}; // names from config.schema.json (x-enum-titles)

const PAPER_SOURCES = [
  { id: "arxiv", name: "arXiv API", website: "https://arxiv.org", url: "https://export.arxiv.org/api/query",
    use: "My field: new preprints matching your queries. Also used to look up categories and dates.",
    owner: "arXiv", licence: "Metadata released under CC0" },
  { id: "huggingface-papers", name: "Hugging Face Daily Papers", website: "https://huggingface.co/papers",
    url: "https://huggingface.co/api/daily_papers", use: "Trending in CS: upvotes on papers featured by the community.",
    owner: "Hugging Face, Inc.", licence: "Not stated; only titles, IDs and upvote counts are used" },
  { id: "hackernews-arxiv", name: "Hacker News (arXiv links)", website: "https://news.ycombinator.com",
    url: "https://hn.algolia.com/api/v1/search", use: "Trending in CS: points on stories linking to arxiv.org.",
    owner: "Y Combinator (search by Algolia)", licence: "Not stated; only points and arXiv IDs are used" },
  { id: "semantic-scholar", name: "Semantic Scholar", website: "https://www.semanticscholar.org",
    url: "https://api.semanticscholar.org/graph/v1/paper/search/bulk",
    use: "Rising in CS: citation counts for papers 60 days to 12 months old.",
    owner: "Allen Institute for AI", licence: "API licence requires attribution to Semantic Scholar" },
];

function hoursLabel(h) {
  return h > 48 && h % 24 === 0 ? `${h / 24} days` : `${h} hours`;
}

function li(parent, ...content) {
  const item = el("li");
  item.append(...content);
  parent.append(item);
}

function renderRules(c) {
  const rules = $("rules");
  const ed = c.edition;
  const sections = c.sections.map((s) => `${s.title} ${s.limit}`).join(", ");
  li(rules, `Only configured sources are read: ${c.sources.filter((s) => s.enabled).length} news feeds and four paper APIs. Nothing is scraped from web pages.`);
  li(rules, `Time window: items from the last ${hoursLabel(c.sections[0].window_hours)}`
    + c.sections.filter((s) => s.window_hours !== c.sections[0].window_hours)
      .map((s) => `; ${s.title.toLowerCase()} from the last ${hoursLabel(s.window_hours)}`).join("")
    + `. Items shown in any edition of the last ${ed.repeat_lookback_days} days are never repeated.`);
  li(rules, "Duplicates are merged: the same link (ignoring tracking parameters), or headlines that share at least "
    + `${ed.dedupe.min_shared_words} meaningful words and ${Math.round(ed.dedupe.title_overlap * 100)}% of the shorter headline. `
    + "Every outlet that covered the story stays linked. The headline shown comes from the source listed first in the configuration.");
  li(rules, "Ranking within a section: stories covered by more outlets come first, then the newest. "
    + `No outlet may take more than ${ed.max_per_source_in_section} places in a section.`);
  li(rules, `Front page: the ${ed.front_page.size} stories covered by the most outlets across `
    + `${c.sections.filter((s) => s.front_page).map((s) => s.title).join(", ")}, newest first on ties, `
    + `at most ${ed.front_page.max_per_source} per outlet. They are not repeated in the sections below.`);
  li(rules, `Section limits: ${sections}.`);
  const boosted = c.keywords.boosted.length ? c.keywords.boosted.join(", ") : "none";
  const muted = c.keywords.muted.length ? c.keywords.muted.join(", ") : "none";
  li(rules, `Keywords match whole words, ignoring case, in German and English. Boosted (${boosted}) count like `
    + `${c.keywords.boost_weight} extra covering outlet within their section, never on the front page. Muted (${muted}) are hidden and listed under “What was left out”.`);
  li(rules, `Estimated skim time: ${ed.reading.seconds_per_story} s per story, ${ed.reading.seconds_per_teaser} s per teaser, ${ed.reading.seconds_per_paper} s per paper.`);
  li(rules, "If a source fails, the edition is made without it and the failure is shown in “About this edition”. If every source fails, no edition is published.");

  const p = c.papers;
  const pr = $("paper-rules");
  li(pr, `${p.my_field.title}: arXiv preprints from the last ${p.my_field.window_days} days matching `
    + p.my_field.queries.map((q) => `“${q.label}”`).join(", ") + `; newest first, up to ${p.my_field.limit}.`);
  li(pr, `${p.trending.title}: last ${p.trending.window_days} days. Hugging Face upvotes and Hacker News points (stories with at least ${p.trending.hn_min_points} points) are each divided by that source's highest value, then added; papers found on both get +${p.trending.found_in_both_bonus}. At most ${p.trending.max_per_category} per arXiv category.`);
  li(pr, `${p.rising.title} (${p.rising.weekdays.map((d) => d[0].toUpperCase() + d.slice(1)).join(", ")} only): Semantic Scholar computer science papers ${p.rising.min_age_days} to ${p.rising.max_age_days} days old with at least ${p.rising.min_citations} citations, ranked by citations per month. At most ${p.rising.max_per_category} per category.`);
  li(pr, "A paper that fits several groups is shown once, in the first group. Versions of the same arXiv paper count as one.");
}

function fact(dl, term, value) {
  dl.append(el("dt", null, term));
  const dd = el("dd");
  dd.append(value ?? "unknown");
  dl.append(dd);
}

function statusValue(status) {
  if (!status) return el("span", null, "not fetched yet");
  const wrap = el("span");
  wrap.append(status.last_success ? timeEl(status.last_success) : "never");
  if (status.last_error) {
    wrap.append(" · ", el("span", "status-failed", `last attempt failed: ${status.last_error}`));
  }
  return wrap;
}

function renderSource(s, status, sectionTitle) {
  const entry = el("article", "source-entry");
  const h = el("h3");
  h.append(link(s.website, s.name));
  entry.append(h);
  const dl = el("dl", "source-facts");
  fact(dl, "Section", sectionTitle + (s.enabled ? "" : " (disabled)"));
  fact(dl, "Feed", link(s.url, s.url));
  fact(dl, "Owner", s.owner);
  fact(dl, "Funding", FUNDING[s.funding] || s.funding);
  fact(dl, "Evidence", s.evidence ? link(s.evidence, s.evidence) : "none found, so owner or funding may be unknown");
  fact(dl, "Language", LANGUAGES[s.language] || s.language);
  fact(dl, "Paywall", PAYWALL[s.paywall] || PAYWALL.unknown);
  fact(dl, "Teaser shown", s.teaser_allowed ? "yes, the terms allow it" : "no");
  fact(dl, "Last successful fetch", statusValue(status));
  entry.append(dl);
  return entry;
}

function renderPaperSource(s, status) {
  const entry = el("article", "source-entry");
  const h = el("h3");
  h.append(link(s.website, s.name));
  entry.append(h);
  const dl = el("dl", "source-facts");
  fact(dl, "Used for", s.use);
  fact(dl, "Endpoint", link(s.url, s.url));
  fact(dl, "Operator", s.owner);
  fact(dl, "Terms", s.licence);
  fact(dl, "Last successful fetch", statusValue(status));
  entry.append(dl);
  return entry;
}

async function init() {
  const [exported, schema] = await Promise.all([getJson("config.json"), getJson("config.schema.json")]);
  FUNDING = schema.properties.sources.items.properties.funding["x-enum-titles"];
  const c = exported.config;
  const version = $("config-version");
  if (exported.config_url) version.append(" (", link(exported.config_url, exported.commit), ")");
  else version.append(` (commit ${exported.commit})`);
  renderRules(c);

  let status = {};
  try {
    status = (await getJson(`${DATA}/status.json`)).sources;
  } catch { /* no run yet: every source shows "not fetched yet" */ }

  const holder = $("news-sources");
  for (const section of c.sections) {
    const sources = c.sources.filter((s) => s.section === section.id);
    if (!sources.length) continue;
    holder.append(el("h3", "group-heading", section.title));
    const list = el("div", "source-list");
    sources.forEach((s) => list.append(renderSource(s, status[s.id], section.title)));
    holder.append(list);
  }
  PAPER_SOURCES.forEach((s) => $("paper-sources").append(renderPaperSource(s, status[s.id])));
}

init().catch((err) => {
  $("status").textContent = `Could not load the configuration (${err.message}).`;
});
