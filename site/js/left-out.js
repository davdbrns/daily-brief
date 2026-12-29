/* Daily Brief: "What was left out" for one edition (data/candidates/YYYY-MM-DD.json). */
"use strict";

const SHOW_AT_MOST = 300;
let candidates = [];

/** Reasons carry details ("muted: football"); the filter groups them by their kind. */
function reasonKind(reason) {
  if (reason.startsWith("older than")) return "Outside the time window";
  if (reason.startsWith("already in the edition")) return "Already in an earlier edition";
  if (reason.startsWith("duplicate")) return "Duplicate (linked as extra coverage)";
  if (reason.startsWith("muted")) return "Muted keyword";
  if (reason.startsWith("source limit")) return "Source limit per section";
  if (reason === "section full") return "Section full";
  return "Other";
}

function renderCandidate(c) {
  const node = el("article", "story");
  node.append(headline(c), storyMeta(c));
  const p = el("p", "left-reason");
  p.append(el("b", null, "Left out: "), c.reason);
  node.append(p);
  return node;
}

function update() {
  const kind = $("reason").value;
  const section = $("section").value;
  const terms = $("q").value.toLocaleLowerCase().split(/\s+/).filter(Boolean);
  const shown = candidates.filter((c) =>
    (!kind || reasonKind(c.reason) === kind)
    && (!section || c.section === section)
    && terms.every((t) => c.title.toLocaleLowerCase().includes(t)));
  const results = $("results");
  results.replaceChildren();
  shown.slice(0, SHOW_AT_MOST).forEach((c) => results.append(renderCandidate(c)));
  $("status").textContent = `${shown.length} of ${candidates.length} candidates`
    + (shown.length > SHOW_AT_MOST ? `, showing the first ${SHOW_AT_MOST}. Narrow the filters to see the rest.` : ".");
}

async function init() {
  const date = new URLSearchParams(location.search).get("date");
  if (!date || !/^\d{4}-\d{2}-\d{2}$/.test(date)) {
    $("status").textContent = "No edition chosen. Open this page from an edition.";
    return;
  }
  document.title = `What was left out, ${date} · Daily Brief`;
  const intro = $("intro");
  intro.replaceChildren(
    "Every news item the fetcher saw for the edition of ",
    pageLink(`./?date=${date}`, longDate(date)),
    " but did not show, with the reason. This data is kept for 14 days.",
  );

  let data;
  try {
    data = await getJson(`${DATA}/candidates/${date}.json`);
  } catch {
    $("status").textContent = `No candidate data for ${date}. It is kept for 14 days, or there was no edition that day.`;
    $("filters").hidden = true;
    return;
  }
  candidates = data.left_out;

  const counts = new Map();
  for (const c of candidates) counts.set(reasonKind(c.reason), (counts.get(reasonKind(c.reason)) || 0) + 1);
  for (const [kind, n] of [...counts].sort((a, b) => b[1] - a[1])) $("reason").append(new Option(`${kind} (${n})`, kind));
  for (const s of [...new Set(candidates.map((c) => c.section))].sort()) $("section").append(new Option(s, s));

  for (const id of ["reason", "section", "q"]) $(id).addEventListener("input", update);
  $("filters").addEventListener("submit", (e) => e.preventDefault());
  update();
}

init().catch((err) => { $("status").textContent = `Could not load (${err.message}).`; });
