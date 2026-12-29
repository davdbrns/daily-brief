/* Daily Brief: the Saved page, with JSON export and import. */
"use strict";

const EXPORT_FORMAT = "daily-brief-saved";

function render(message) {
  const items = Object.values(savedItems.all()).sort((a, b) => (a.saved_at < b.saved_at ? 1 : -1));
  const results = $("results");
  results.replaceChildren();
  // Unsaving re-renders the list, so the item disappears right away.
  items.forEach((item) => results.append(renderItem(item, { edition: Boolean(item.date), onChange: () => render() })));
  $("status").textContent = message || (items.length
    ? `${items.length} saved item${items.length === 1 ? "" : "s"}, newest first.`
    : "Nothing saved yet. Use Save under any story or paper.");
}

function exportSaved() {
  const payload = { format: EXPORT_FORMAT, version: 1, exported_at: new Date().toISOString(), items: savedItems.all() };
  const blob = new Blob([JSON.stringify(payload, null, 1)], { type: "application/json" });
  const a = el("a");
  a.href = URL.createObjectURL(blob);
  a.download = `daily-brief-saved-${todayInBerlin()}.json`;
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

/** Keep only well-formed items with an http(s) link; everything else in the file is ignored. */
function cleanItem(item) {
  if (!item || typeof item !== "object" || typeof item.title !== "string" || !safeUrl(item.link)) return null;
  const text = (v) => (typeof v === "string" ? v.slice(0, 500) : undefined);
  const clean = {
    kind: item.kind === "paper" ? "paper" : "story",
    id: text(item.id), title: item.title.slice(0, 500), link: item.link,
    source: text(item.source), source_id: text(item.source_id), section: text(item.section),
    language: text(item.language), paywall: text(item.paywall), published: text(item.published),
    reason: text(item.reason), date: /^\d{4}-\d{2}-\d{2}$/.test(item.date) ? item.date : undefined,
    saved_at: text(item.saved_at) || new Date().toISOString(),
    arxiv_id: text(item.arxiv_id), submitted: text(item.submitted), category: text(item.category),
    venue: text(item.venue), preprint: item.preprint === true, score: typeof item.score === "number" ? item.score : null,
    score_source: text(item.score_source), retrieved: text(item.retrieved), group: text(item.group),
    authors: Array.isArray(item.authors) ? item.authors.filter((a) => typeof a === "string").slice(0, 50) : undefined,
    also: Array.isArray(item.also)
      ? item.also.filter((o) => o && safeUrl(o.link)).map((o) => ({ source: text(o.source), link: o.link }))
      : [],
    discussion: safeUrl(item.discussion) ? item.discussion : undefined,
  };
  return clean.kind === "paper" || clean.id ? clean : null;
}

async function importSaved(file) {
  let data;
  try {
    data = JSON.parse(await file.text());
  } catch {
    render("That file is not valid JSON. Nothing was imported.");
    return;
  }
  if (data?.format !== EXPORT_FORMAT || typeof data.items !== "object") {
    render("That file is not a Daily Brief export. Nothing was imported.");
    return;
  }
  const current = savedItems.all();
  let added = 0;
  let skipped = 0;
  for (const raw of Object.values(data.items)) {
    const item = cleanItem(raw);
    if (!item) { skipped++; continue; }
    const id = itemId(item);
    if (!(id in current)) { current[id] = item; added++; }
  }
  savedItems.replace(current);
  render(`Imported ${added} new item${added === 1 ? "" : "s"}${skipped ? `, skipped ${skipped} invalid` : ""}.`);
}

$("export").addEventListener("click", exportSaved);
$("import-file").addEventListener("change", (e) => {
  const file = e.target.files[0];
  if (file) importSaved(file);
  e.target.value = "";
});
render();
