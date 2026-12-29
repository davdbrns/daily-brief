/* Daily Brief: the edition page. Renders data/editions/YYYY-MM-DD.json (helpers in common.js). */
"use strict";

function renderEdition(ed, file) {
  const isToday = ed.date === todayInBerlin();
  const storyCount = ed.front_page.length + ed.sections.reduce((n, s) => n + s.stories.length, 0);
  const paperCount = ed.papers.reduce((n, g) => n + g.papers.length, 0);
  const withDate = (item) => ({ ...item, date: ed.date });

  document.title = `Daily Brief, ${ed.date}`;
  $("dateline").textContent = longDate(ed.date);
  $("edition-number").textContent = `Edition No. ${ed.edition_number}`;
  $("skim-time").textContent = `About ${ed.skim_minutes} min to skim · ${storyCount} stories · ${paperCount} papers`;
  $("left-out-link").href = `left-out.html?date=${ed.date}`;
  $("left-out-link").hidden = false;

  for (const note of ed.notes || []) {
    const p = el("p", "edition-note");
    p.append(el("b", null, "Changed "), timeEl(note.date), `: ${note.text}`);
    $("notes").append(p);
  }

  const [lead, ...secondary] = ed.front_page;
  if (lead) $("lead").append(renderStory(withDate(lead), { lead: true, isToday }));
  secondary.forEach((s) => $("secondary").append(renderStory(withDate(s), { isToday })));
  document.querySelector(".front").hidden = !lead;

  for (const section of ed.sections) {
    if (!section.stories.length) continue;
    const wrap = el("section", "section");
    wrap.setAttribute("aria-labelledby", `sec-${section.id}`);
    const h = el("h2", "section-title", section.title);
    h.id = `sec-${section.id}`;
    wrap.append(h);
    section.stories.forEach((s) => wrap.append(renderStory(withDate(s), { isToday })));
    $("sections").append(wrap);
  }

  for (const group of ed.papers) {
    const wrap = el("div", "paper-group");
    wrap.append(el("h3", null, group.title));
    if (group.note) wrap.append(el("p", "group-note", group.note));
    group.papers.forEach((p) => wrap.append(renderPaper({ ...p, date: ed.date, group: group.title })));
    $("paper-groups").append(wrap);
  }
  $("papers").hidden = !ed.papers.length;

  renderFacts(ed, file);
  $("the-end").hidden = false;
  $("about-edition").hidden = false;
}

function renderFacts(ed, file) {
  const facts = $("facts");
  const add = (term, value) => {
    facts.append(el("dt", null, term));
    const dd = el("dd");
    dd.append(value);
    facts.append(dd);
  };
  const s = ed.stats;
  add("Created", timeEl(ed.first_created_at || ed.created_at));
  if (ed.first_created_at) add("Last changed", timeEl(ed.created_at));
  add("Sources checked", String(s.sources_checked));
  add("Sources failed", s.sources_failed.length
    ? s.sources_failed.map((f) => `${f.name} (${f.error})`).join("; ")
    : "none");
  add("Items found / selected", `${s.items_found} / ${s.items_selected}`);
  add("What was left out", pageLink(`left-out.html?date=${ed.date}`, "Every candidate and why it was not shown"));
  add("Raw data", link(new URL(file, location.href).href, `${ed.date}.json`));
  add("Config version", ed.config_url ? link(ed.config_url, ed.config_commit) : ed.config_commit);
}

async function load() {
  let index;
  try {
    index = await getJson(`${DATA}/index.json`);
  } catch {
    $("status").textContent = "No edition has been published yet.";
    return;
  }
  const dates = index.editions.map((e) => e.date).sort();
  if (!dates.length) {
    $("status").textContent = "No edition has been published yet.";
    return;
  }

  const wanted = new URLSearchParams(location.search).get("date");
  const date = wanted && /^\d{4}-\d{2}-\d{2}$/.test(wanted) ? wanted : dates.at(-1);
  setupNav(dates.filter((d) => d < date).at(-1), dates.find((d) => d > date));
  setupCalendar(dates, date);

  if (!dates.includes(date)) {
    $("dateline").textContent = longDate(date);
    $("status").textContent = `There is no edition for ${date}. Days without an edition stay missing; nothing is filled in later.`;
    return;
  }
  const file = `${DATA}/editions/${date}.json`;
  renderEdition(await getJson(file), file);
}

function setupNav(prev, next) {
  const wire = (id, date) => {
    if (!date) return;
    const a = $(id);
    a.href = `?date=${date}`;
    a.hidden = false;
  };
  wire("prev-edition", prev);
  wire("next-edition", next);
  document.addEventListener("keydown", (e) => {
    if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
    if (e.target.closest("input, textarea, select, button, [contenteditable]")) return;
    if (e.key === "ArrowLeft" && prev) location.search = `?date=${prev}`;
    if (e.key === "ArrowRight" && next) location.search = `?date=${next}`;
  });
}

function setupCalendar(dates, current) {
  const details = $("calendar");
  details.hidden = false;
  let drawn = false;
  details.addEventListener("toggle", () => {
    if (details.open && !drawn) {
      renderCalendar($("calendar-body"), dates, current);
      drawn = true;
    }
  });
}

load().catch((err) => {
  $("status").textContent = `This edition could not be loaded (${err.message}). The archive is unaffected.`;
});
