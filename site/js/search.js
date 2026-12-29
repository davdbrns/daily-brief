/* Daily Brief: archive search. Month files (data/search/YYYY-MM.json) load only when a search needs them. */
"use strict";

const MAX_RESULTS = 200;
const monthCache = new Map();
let index;

function loadMonth(month) {
  if (!monthCache.has(month)) {
    monthCache.set(month, getJson(`${DATA}/search/${month}.json`).then((d) => d.items).catch(() => []));
  }
  return monthCache.get(month);
}

function haystack(item) {
  return [item.title, item.source, item.reason, item.group, item.category, ...(item.authors || [])]
    .filter(Boolean).join(" ").toLocaleLowerCase();
}

function matches(item, terms, f) {
  if (f.from && item.date < f.from) return false;
  if (f.to && item.date > f.to) return false;
  if (f.section === "papers" && item.kind !== "paper") return false;
  if (f.section && f.section !== "papers" && item.section !== f.section) return false;
  if (f.source && item.source_id !== f.source) return false;
  const text = haystack(item);
  return terms.every((t) => text.includes(t));
}

async function runSearch(f) {
  const terms = f.q.toLocaleLowerCase().split(/\s+/).filter(Boolean);
  if (!terms.length && !f.section && !f.source && !f.from && !f.to) {
    $("status").textContent = "Enter a keyword or choose a filter.";
    $("results").replaceChildren();
    return;
  }
  const months = index.search_months.filter(
    (m) => (!f.from || m >= f.from.slice(0, 7)) && (!f.to || m <= f.to.slice(0, 7)),
  );
  $("status").textContent = `Searching ${months.length} month${months.length === 1 ? "" : "s"}…`;
  const items = (await Promise.all(months.map(loadMonth))).flat();
  const found = items.filter((i) => matches(i, terms, f)).sort((a, b) => (a.date < b.date ? 1 : -1));

  const results = $("results");
  results.replaceChildren();
  found.slice(0, MAX_RESULTS).forEach((item) => results.append(renderItem(item, { edition: true })));
  const shown = Math.min(found.length, MAX_RESULTS);
  $("status").textContent = found.length
    ? `${found.length} result${found.length === 1 ? "" : "s"}${found.length > shown ? `, showing the newest ${shown}` : ""}.`
    : "No results.";
}

function formValues() {
  return Object.fromEntries(["q", "section", "source", "from", "to"].map((k) => [k, $(k).value.trim()]));
}

async function fillFilters() {
  // Section and source names come from the published config; the archive itself is not loaded yet.
  try {
    const { config } = await getJson("config.json");
    for (const s of config.sections) $("section").append(new Option(s.title, s.id));
    $("section").append(new Option("Papers", "papers"));
    for (const s of config.sources) $("source").append(new Option(`${s.name} (${s.id})`, s.id));
  } catch {
    $("section").append(new Option("Papers", "papers"));
  }
}

async function init() {
  try {
    index = await getJson(`${DATA}/index.json`);
  } catch {
    $("status").textContent = "No edition has been published yet, so there is nothing to search.";
    return;
  }
  const dates = index.editions.map((e) => e.date).sort();
  if (dates.length) {
    for (const id of ["from", "to"]) { $(id).min = dates[0]; $(id).max = dates.at(-1); }
  }
  await fillFilters();

  const params = new URLSearchParams(location.search);
  for (const k of ["q", "section", "source", "from", "to"]) if (params.has(k)) $(k).value = params.get(k);

  $("search-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const f = formValues();
    const query = new URLSearchParams(Object.entries(f).filter(([, v]) => v));
    history.replaceState(null, "", query.toString() ? `?${query}` : location.pathname);
    runSearch(f);
  });
  $("reset").addEventListener("click", () => {
    history.replaceState(null, "", location.pathname);
    $("results").replaceChildren();
    $("status").textContent = "";
  });
  if ([...params.keys()].length) runSearch(formValues());
  else $("q").focus();
}

init().catch((err) => { $("status").textContent = `Search could not load (${err.message}).`; });
