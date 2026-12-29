/* Daily Brief: the settings page. The form is built from config.schema.json, so every setting in
 * config.yaml appears with its title, explanation and default, and nothing is hardcoded here. */
"use strict";

const T = window.ConfigTools;
const DRAFT_KEY = "dailybrief.settingsDraft";
const TESTER_DAYS = 14;

const state = {
  schema: null,
  published: null, // config as deployed
  meta: null, // commit, edit_url, …
  draft: null,
  status: {}, // last fetch per source
  errors: [],
  openItems: new WeakSet(), // list entries the user has expanded, kept open across redraws
  testerItems: null, // headlines of the last 14 days, loaded on first use
  transientNote: false,
};

const pathKey = (path) => path.join(".");
const fieldId = (path) => `f-${path.join("-").replace(/[^\w-]/g, "_")}`;

/* ---------- Draft storage ---------- */

function saveDraft() {
  try {
    if (T.equal(state.draft, state.published)) localStorage.removeItem(DRAFT_KEY);
    else localStorage.setItem(DRAFT_KEY, JSON.stringify({ base: state.meta.commit, saved_at: new Date().toISOString(), config: state.draft }));
  } catch { /* storage may be full or disabled: the draft then lives only in this tab */ }
}

function loadDraft() {
  try {
    const stored = JSON.parse(localStorage.getItem(DRAFT_KEY));
    if (stored?.config && typeof stored.config === "object") return stored;
  } catch { /* ignore a damaged draft */ }
  return null;
}

/* ---------- Building the form from the schema ---------- */

function help(schema, required) {
  const p = el("p", "help");
  const parts = [];
  if (schema.description) parts.push(schema.description);
  if ("default" in schema) {
    const d = schema.default;
    const shown = Array.isArray(d) ? (d.length ? d.map(T.humanize).join(", ") : "none")
      : typeof d === "boolean" ? (d ? "on" : "off")
        : schema["x-enum-titles"]?.[d] ?? d;
    parts.push(`Default: ${shown}.`);
  }
  if (!required) parts.push("Optional.");
  p.textContent = parts.join(" ");
  return p;
}

function errorSlot(path) {
  const p = el("p", "error");
  p.id = `${fieldId(path)}-error`;
  p.dataset.errorFor = pathKey(path);
  p.hidden = true;
  return p;
}

function choicesFor(schema) {
  if (schema["x-choices-from"] === "sections") return state.draft.sections.map((s) => [s.id, `${s.title} (${s.id})`]);
  return null;
}

/** One input for a single value: number, text, yes/no or a choice. */
function renderField(schema, path, required) {
  const id = fieldId(path);
  const value = T.getAt(state.draft, path);
  const wrap = el("div", "field");
  wrap.dataset.field = pathKey(path);
  const kind = schema.type === "boolean" ? "boolean" : schema.type === "integer" || schema.type === "number" ? "number" : "string";
  let input;

  const choices = schema.enum ? schema.enum.map((v) => [v, schema["x-enum-titles"]?.[v] ?? v]) : choicesFor(schema);
  if (choices) {
    input = el("select");
    if (!choices.some(([v]) => v === value)) input.append(new Option(value ? `${value} (unknown)` : "Choose…", value ?? ""));
    for (const [v, label] of choices) input.append(new Option(label, v));
    input.value = value ?? "";
    if (schema["x-choices-from"]) input.dataset.choices = schema["x-choices-from"];
  } else if (kind === "boolean") {
    input = el("input");
    input.type = "checkbox";
    input.checked = Boolean(value);
  } else if (kind === "number") {
    input = el("input");
    input.type = "number";
    input.inputMode = schema.type === "integer" ? "numeric" : "decimal";
    input.step = schema.type === "integer" ? "1" : "any";
    if (schema.minimum !== undefined) input.min = schema.minimum;
    if (schema.maximum !== undefined) input.max = schema.maximum;
    input.value = value ?? "";
  } else {
    input = el("input");
    input.type = "text";
    if (/^\^https\?/.test(schema.pattern || "")) input.inputMode = "url";
    input.spellcheck = false;
    input.value = value ?? "";
  }
  input.id = id;
  input.dataset.path = JSON.stringify(path);
  input.dataset.kind = kind;
  input.dataset.optional = String(!required);
  const helpEl = help(schema, required);
  helpEl.id = `${id}-help`;
  input.setAttribute("aria-describedby", `${id}-help ${id}-error`);

  const title = schema.title || T.humanize(path.at(-1));
  if (kind === "boolean") {
    const label = el("label", "check");
    label.append(input, ` ${title}`);
    wrap.append(label);
  } else {
    const label = el("label", null, title);
    label.htmlFor = id;
    wrap.append(label, input);
  }
  wrap.append(helpEl, errorSlot(path));
  return wrap;
}

function renderObject(schema, path) {
  const box = el("div", "fields");
  for (const [key, child] of Object.entries(schema.properties)) {
    const childPath = [...path, key];
    const required = (schema.required || []).includes(key);
    if (child.type === "object" || child.type === "array") {
      const fs = el("fieldset", "subgroup");
      fs.append(el("legend", null, child.title || T.humanize(key)));
      if (child.description || "default" in child) fs.append(help(child, true));
      fs.append(renderNode(child, childPath), errorSlot(childPath));
      box.append(fs);
    } else {
      box.append(renderField(child, childPath, required));
    }
  }
  return box;
}

function renderNode(schema, path) {
  if (schema.type === "object" && schema.properties) return renderObject(schema, path);
  if (schema.type === "object") return renderMap(schema, path);
  if (schema.items?.type === "object") return renderObjectList(schema, path);
  if (schema.items?.enum) return renderChoiceSet(schema, path);
  return renderStringList(schema, path);
}

/** A list of entries (sources, sections, queries): each folds open, can move, be removed or added. */
function renderObjectList(schema, path) {
  const wrap = el("div", "item-list");
  const name = schema["x-item-name"] || "entry";

  const draw = (focusIndex) => {
    wrap.replaceChildren();
    const items = T.getAt(state.draft, path) || [];
    items.forEach((item, i) => {
      const d = el("details", "item");
      d.dataset.list = pathKey(path);
      d.dataset.index = i;
      d.open = state.openItems.has(item) || i === focusIndex;
      d.addEventListener("toggle", () => (d.open ? state.openItems.add(item) : state.openItems.delete(item)));
      const summary = el("summary");
      summary.append(...summaryParts(schema, path, item, i));
      d.append(summary, renderObject(schema.items, [...path, i]));

      const tools = el("div", "item-tools");
      const label = T.itemLabel(schema, item, i);
      const button = (text, aria, onClick, disabled) => {
        const b = el("button", "button secondary small", text);
        b.type = "button";
        b.setAttribute("aria-label", aria);
        b.disabled = Boolean(disabled);
        b.addEventListener("click", onClick);
        tools.append(b);
      };
      const move = (to) => {
        items.splice(to, 0, items.splice(i, 1)[0]);
        draw();
        changed();
        wrap.querySelectorAll("details.item")[to]?.querySelector("summary").focus();
      };
      button("Move up", `Move “${label}” up`, () => move(i - 1), i === 0);
      button("Move down", `Move “${label}” down`, () => move(i + 1), i === items.length - 1);
      button(`Remove ${name}`, `Remove “${label}”`, () => {
        items.splice(i, 1);
        draw();
        changed();
        (wrap.querySelector("details.item summary") || wrap.querySelector(".add")).focus();
      });
      d.append(tools);
      wrap.append(d);
    });

    const add = el("button", "button secondary add", `Add ${name}`);
    add.type = "button";
    add.addEventListener("click", () => {
      const list = T.getAt(state.draft, path) || [];
      const item = T.newItem(schema.items, { sections: state.draft.sections.map((s) => s.id) });
      list.push(item);
      state.openItems.add(item);
      draw();
      changed();
      wrap.querySelectorAll("details.item")[list.length - 1]?.querySelector("input, select")?.focus();
    });
    wrap.append(add);
    if (focusIndex !== undefined) wrap.querySelectorAll("details.item")[focusIndex]?.scrollIntoView({ block: "nearest" });
  };
  wrap.redraw = draw;
  draw();
  return wrap;
}

/** Summary line of a list entry: its name, key facts, and for sources the last fetch. */
function summaryParts(schema, path, item, i) {
  const parts = [el("span", "item-name", T.itemLabel(schema, item, i))];
  const facts = (schema["x-summary-fields"] || []).map((f) => item[f]).filter(Boolean);
  if (item.enabled === false) facts.push("disabled");
  if (path[0] === "sources") {
    const s = state.status[item.id];
    if (s?.last_error) facts.push(`last fetch failed: ${s.last_error}`);
    else if (!s) facts.push("not fetched yet");
  }
  if (facts.length) parts.push(el("span", "item-facts", ` · ${facts.join(" · ")}`));
  parts.push(el("span", "item-errors"));
  return parts;
}

function refreshSummary(input) {
  const d = input.closest("details.item");
  if (!d) return;
  const listPath = d.dataset.list.split(".");
  const schema = T.schemaAt(state.schema, listPath);
  const item = T.getAt(state.draft, [...listPath, Number(d.dataset.index)]);
  d.querySelector("summary").replaceChildren(...summaryParts(schema, listPath, item, Number(d.dataset.index)));
}

/** Keywords: a list of words with Add and Remove. */
function renderStringList(schema, path) {
  const wrap = el("div", "word-list");
  wrap.dataset.list = pathKey(path);
  const list = el("ul", "chips");
  const id = fieldId(path);
  const row = el("div", "chip-add");
  const input = el("input");
  input.type = "text";
  input.id = `${id}-new`;
  input.setAttribute("aria-label", `Add to ${schema.title || T.humanize(path.at(-1))}`);
  const add = el("button", "button secondary small", "Add");
  add.type = "button";
  const note = el("p", "error");
  note.hidden = true;
  note.setAttribute("role", "status");
  row.append(input, add);

  const draw = () => {
    list.replaceChildren();
    const words = T.getAt(state.draft, path) || [];
    if (!words.length) list.append(el("li", "empty", "None yet."));
    words.forEach((word, i) => {
      const li = el("li");
      li.append(el("span", null, word), el("span", "chip-count"));
      li.querySelector(".chip-count").dataset.keyword = word;
      const remove = el("button", "chip-remove", "×");
      remove.type = "button";
      remove.setAttribute("aria-label", `Remove “${word}”`);
      remove.addEventListener("click", () => {
        words.splice(i, 1);
        draw();
        changed();
        input.focus();
      });
      li.append(remove);
      list.append(li);
    });
    showKeywordCounts();
  };
  const submit = () => {
    const word = input.value.trim().replace(/\s+/g, " ");
    note.hidden = true;
    if (!word) return;
    const words = T.getAt(state.draft, path);
    if (words.some((w) => w.toLowerCase() === word.toLowerCase())) {
      note.textContent = `“${word}” is already in the list.`;
      note.hidden = false;
      return;
    }
    words.push(word);
    input.value = "";
    draw();
    changed();
  };
  add.addEventListener("click", submit);
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter") { e.preventDefault(); submit(); }
  });
  wrap.redraw = draw;
  wrap.append(list, row, note);
  draw();
  return wrap;
}

/** Weekdays: one checkbox per allowed value. */
function renderChoiceSet(schema, path) {
  const box = el("div", "choice-set");
  const options = schema.items.enum;
  for (const option of options) {
    const label = el("label", "check");
    const check = el("input");
    check.type = "checkbox";
    check.value = option;
    check.checked = (T.getAt(state.draft, path) || []).includes(option);
    check.addEventListener("change", () => {
      const chosen = [...box.querySelectorAll("input:checked")].map((b) => b.value);
      T.setAt(state.draft, path, options.filter((o) => chosen.includes(o)));
      changed();
    });
    label.append(check, ` ${T.humanize(option)}`);
    box.append(label);
  }
  return box;
}

/** Host intervals: name and number pairs. */
function renderMap(schema, path) {
  const wrap = el("div", "map");
  const draw = () => {
    wrap.replaceChildren();
    const entries = Object.entries(T.getAt(state.draft, path) || {});
    const sync = () => {
      const obj = {};
      for (const r of wrap.querySelectorAll(".map-row")) {
        const [k, v] = r.querySelectorAll("input");
        // An empty number stays null, so the validator reports it instead of silently dropping the host.
        if (k.value.trim()) obj[k.value.trim()] = v.value === "" ? null : Number(v.value);
      }
      T.setAt(state.draft, path, obj);
      changed();
    };
    entries.forEach(([key, value], i) => {
      const r = el("div", "map-row");
      const k = el("input");
      k.type = "text";
      k.value = key;
      k.setAttribute("aria-label", `Host ${i + 1}`);
      k.spellcheck = false;
      const v = el("input");
      v.type = "number";
      v.step = "any";
      v.min = schema.additionalProperties.minimum;
      v.max = schema.additionalProperties.maximum;
      v.value = value;
      v.setAttribute("aria-label", `Seconds for host ${i + 1}`);
      const remove = el("button", "button secondary small", "Remove");
      remove.type = "button";
      remove.addEventListener("click", () => { r.remove(); sync(); draw(); });
      k.addEventListener("change", sync);
      v.addEventListener("input", sync);
      r.append(k, v, remove);
      wrap.append(r);
    });
    const add = el("button", "button secondary small add", "Add host");
    add.type = "button";
    add.addEventListener("click", () => {
      const obj = T.getAt(state.draft, path);
      let name = "example.org";
      for (let n = 2; name in obj; n++) name = `example${n}.org`;
      obj[name] = 1;
      draw();
      changed();
      wrap.querySelectorAll(".map-row input")[Object.keys(obj).length * 2 - 2]?.select();
    });
    wrap.append(add);
  };
  draw();
  return wrap;
}

function renderForm() {
  const form = $("config-form");
  form.replaceChildren();
  const toc = $("toc-groups");
  toc.replaceChildren();
  for (const [key, schema] of Object.entries(state.schema.properties)) {
    const section = el("section", "settings-group");
    section.id = `group-${key}`;
    const h = el("h2", "section-title", schema.title || T.humanize(key));
    h.id = `group-${key}-title`;
    section.setAttribute("aria-labelledby", h.id);
    section.append(h);
    if (schema.description) section.append(el("p", "group-intro", schema.description));
    section.append(renderNode(schema, [key]), errorSlot([key]));
    form.append(section);
    toc.append(pageLink(`#group-${key}`, schema.title || T.humanize(key)));
  }
}

/* ---------- Reacting to edits ---------- */

function readInput(input) {
  const { kind, optional } = input.dataset;
  if (kind === "boolean") return input.checked;
  if (kind === "number") {
    if (input.value === "") return undefined; // empty or not a number: reported as required
    return Number(input.value);
  }
  if (optional === "true" && input.value === "") return undefined;
  return input.value;
}

function onEdit(e) {
  const input = e.target;
  if (!input.dataset?.path) return;
  const path = JSON.parse(input.dataset.path);
  T.setAt(state.draft, path, readInput(input));
  refreshSummary(input);
  if (path[0] === "sections" && path.at(-1) === "id" && e.type === "change") refreshSectionChoices();
  changed();
}

function refreshSectionChoices() {
  for (const select of document.querySelectorAll('select[data-choices="sections"]')) {
    const path = JSON.parse(select.dataset.path);
    select.closest(".field").replaceWith(renderField(T.schemaAt(state.schema, path), path, true));
  }
}

let pending = 0;
/** Re-check everything after an edit (batched while typing). A timer, not requestAnimationFrame, so it also runs in background tabs. */
function changed() {
  if (state.transientNote) { $("draft-note").hidden = true; state.transientNote = false; }
  saveDraft();
  clearTimeout(pending);
  pending = setTimeout(update, 30);
}

function update() {
  state.errors = T.validate(state.schema, state.draft);
  showErrors();
  showChanges();
  if ($("preview").open) $("yaml").textContent = T.toYaml(state.schema, state.draft);
}

/** The label of a path, e.g. "Sources › heise › Feed URL", for the error summary. */
function describePath(path) {
  const labels = [];
  let node = state.schema;
  path.forEach((key, i) => {
    if (typeof key === "number") {
      labels.push(T.itemLabel(node, T.getAt(state.draft, path.slice(0, i + 1)), key));
      node = node.items;
    } else {
      node = node?.properties?.[key] ?? node?.additionalProperties;
      labels.push(node?.title || key);
    }
  });
  return labels.join(" › ");
}

function showErrors() {
  for (const slot of document.querySelectorAll(".error[data-error-for]")) {
    slot.hidden = true;
    slot.textContent = "";
  }
  for (const node of document.querySelectorAll("[aria-invalid]")) node.removeAttribute("aria-invalid");
  for (const node of document.querySelectorAll(".item-errors")) node.textContent = "";

  const list = $("error-list");
  list.replaceChildren();
  for (const error of state.errors) {
    // Show the message at the field, or at the closest group that is on the page.
    let path = error.path;
    let slot;
    while (!(slot = document.querySelector(`.error[data-error-for="${CSS.escape(pathKey(path))}"]`)) && path.length) path = path.slice(0, -1);
    if (slot) {
      slot.textContent = slot.textContent ? `${slot.textContent} ${error.message}.` : `${capitalize(error.message)}.`;
      slot.hidden = false;
      slot.closest(".field")?.querySelector("input, select")?.setAttribute("aria-invalid", "true");
      const summary = slot.closest("details.item")?.querySelector(".item-errors");
      if (summary) summary.textContent = " · needs fixing";
    }
    const li = el("li");
    const a = el("a", null, `${describePath(error.path) || "Config"}: ${error.message}`);
    a.href = `#${slot?.id || "config-form"}`;
    a.addEventListener("click", (e) => {
      e.preventDefault();
      if (!slot) return;
      for (let d = slot.closest("details"); d; d = d.parentElement.closest("details")) d.open = true;
      const target = slot.closest(".field")?.querySelector("input, select") || slot;
      target.scrollIntoView({ block: "center" });
      target.focus?.();
    });
    li.append(a);
    list.append(li);
  }
  $("error-summary").hidden = !state.errors.length;
  $("copy").disabled = state.errors.length > 0;
  $("copy").title = state.errors.length ? "Fix the problems listed above first" : "";
}

const capitalize = (s) => s.charAt(0).toUpperCase() + s.slice(1);

function showChanges() {
  const changes = T.diff(state.schema, state.published, state.draft);
  const list = $("change-list");
  list.replaceChildren();
  changes.forEach((c) => list.append(el("li", null, c.text)));
  const n = changes.length;
  $("change-count").textContent = n
    ? `${n} unsaved change${n === 1 ? "" : "s"} compared with the published config:`
    : "No unsaved changes. The settings below are the published config.";

  const before = T.describeEstimate(T.estimate(state.published));
  let after = before;
  try {
    after = T.describeEstimate(T.estimate(state.draft));
  } catch { /* the draft is incomplete; keep the published estimate */ }
  $("reading").textContent = n && after !== before
    ? `Estimated skim time with every section full: ${before} now, ${after} with your changes.`
    : `Estimated skim time with every section full: ${before}.`;

  const errors = state.errors.length;
  $("savebar-text").textContent = !n ? "No unsaved changes"
    : `${n} unsaved change${n === 1 ? "" : "s"}${errors ? ` · ${errors} problem${errors === 1 ? "" : "s"} to fix` : ""}`;
  $("savebar").classList.toggle("has-changes", n > 0);
  $("savebar").classList.toggle("has-errors", errors > 0);
  $("discard").disabled = !n;
}

/* ---------- Saving ---------- */

function setupSaving() {
  const step = $("edit-step");
  if (safeUrl(state.meta.edit_url)) {
    step.append(link(state.meta.edit_url, "Open config.yaml on GitHub"), ", select everything, paste, and commit.");
  } else {
    step.append("Open config.yaml in your repository on GitHub (or in your local copy), replace everything with the copied text, and commit. A direct link appears here once the site runs on GitHub Pages.");
  }

  $("copy").addEventListener("click", async () => {
    const text = T.toYaml(state.schema, state.draft);
    const status = $("copy-status");
    try {
      await navigator.clipboard.writeText(text);
      status.textContent = ` Copied ${text.split("\n").length - 1} lines.`;
    } catch {
      $("preview").open = true;
      $("yaml").textContent = text;
      getSelection().selectAllChildren($("yaml"));
      $("yaml").focus();
      status.textContent = " This browser blocked copying. The text is selected below: press Ctrl+C (or ⌘C).";
    }
  });

  $("discard").addEventListener("click", () => {
    if (!confirm("Discard all unsaved changes and go back to the published config?")) return;
    replaceDraft(T.clone(state.published), "Changes discarded.");
  });

  $("reset").addEventListener("click", () => {
    if (!confirm("Reset every setting that has a default to it? Keyword lists are emptied. Your sources, sections and arXiv queries are kept. You can still discard this afterwards.")) return;
    replaceDraft(T.applyDefaults(state.schema, state.draft), "Settings reset to their defaults. This is a draft until you copy it into GitHub.");
  });

  $("preview").addEventListener("toggle", () => {
    if ($("preview").open) $("yaml").textContent = T.toYaml(state.schema, state.draft);
  });
}

function replaceDraft(config, message) {
  state.draft = config;
  saveDraft();
  renderForm();
  update();
  $("copy-status").textContent = "";
  const note = $("draft-note");
  note.textContent = message;
  note.hidden = false;
  state.transientNote = true; // hidden again at the next edit
}

/* ---------- Display settings (instant, browser only) ---------- */

function setupDisplay() {
  let theme = "system";
  let size = "1";
  try {
    theme = localStorage.getItem(STORE.theme) || "system";
    size = localStorage.getItem(STORE.size) || "1";
  } catch { /* storage disabled */ }
  for (const r of document.querySelectorAll('input[name="theme"]')) r.checked = r.value === theme;
  for (const r of document.querySelectorAll('input[name="textsize"]')) r.checked = r.value === size;

  const status = $("display-status");
  for (const r of document.querySelectorAll('input[name="theme"], input[name="textsize"]')) {
    r.addEventListener("change", () => {
      try {
        if (r.name === "theme") {
          if (r.value === "system") { localStorage.removeItem(STORE.theme); delete document.documentElement.dataset.theme; } else localStorage.setItem(STORE.theme, r.value);
        } else {
          localStorage.setItem(STORE.size, r.value);
          document.documentElement.style.setProperty("--text-scale", r.value);
        }
        applyDisplaySettings();
        status.textContent = "Saved in this browser.";
      } catch {
        status.textContent = "This browser does not allow saving settings.";
      }
    });
  }
}

/* ---------- Keyword tester ---------- */

async function loadTesterItems() {
  if (state.testerItems) return state.testerItems;
  const index = await getJson(`${DATA}/index.json`);
  const today = todayInBerlin();
  const cutoff = new Date(`${today}T12:00:00Z`);
  cutoff.setUTCDate(cutoff.getUTCDate() - (TESTER_DAYS - 1));
  const dates = index.editions.map((e) => e.date).filter((d) => d >= cutoff.toISOString().slice(0, 10));

  const items = [];
  await Promise.all(dates.map(async (date) => {
    try {
      const ed = await getJson(`${DATA}/editions/${date}.json`);
      for (const s of [...ed.front_page, ...ed.sections.flatMap((sec) => sec.stories)]) {
        items.push({ date, title: s.title, teaser: s.teaser, source: s.source, link: s.link, shown: true });
      }
    } catch { /* missing edition: skip */ }
    try {
      const c = await getJson(`${DATA}/candidates/${date}.json`);
      for (const s of c.left_out) items.push({ date, title: s.title, source: s.source, link: s.link, shown: false, reason: s.reason });
    } catch { /* candidates are kept 14 days */ }
  }));
  items.sort((a, b) => (a.date < b.date ? 1 : -1));
  state.testerItems = { items, days: dates.length };
  return state.testerItems;
}

/** The headline with each match wrapped in <mark>, built from text nodes only. */
function highlighted(text, keyword) {
  const out = el("span");
  const pattern = T.keywordPattern(keyword, "giu");
  let last = 0;
  for (const m of text.matchAll(pattern)) {
    out.append(text.slice(last, m.index), el("mark", null, m[0]));
    last = m.index + m[0].length;
  }
  out.append(text.slice(last));
  return out;
}

async function runTester(keyword) {
  const status = $("tester-status");
  const results = $("tester-results");
  results.replaceChildren();
  if (!keyword) { status.textContent = "Type a keyword first."; return; }
  status.textContent = "Loading the last 14 days…";
  let data;
  try {
    data = await loadTesterItems();
  } catch {
    status.textContent = "No editions found to test against.";
    return;
  }
  const hits = data.items.filter((i) => T.firstMatch([keyword], i.title, i.teaser));
  const shown = hits.filter((h) => h.shown).length;
  status.textContent = `“${keyword}” matches ${hits.length} of ${data.items.length} headlines from ${data.days} edition${data.days === 1 ? "" : "s"}: `
    + `${shown} shown, ${hits.length - shown} left out. Muted, it would hide all ${hits.length}; boosted, it would lift them within their sections (never on the front page).`;
  for (const h of hits.slice(0, 100)) {
    const li = el("li");
    const title = el("p", "tester-title");
    title.append(highlighted(h.title, keyword));
    li.append(title);
    li.append(metaLine([
      el("span", "source", h.source),
      el("span", null, shortDate(h.date)),
      el("span", h.shown ? "tester-shown" : null, h.shown ? "shown" : `left out: ${h.reason}`),
    ]));
    results.append(li);
  }
  if (hits.length > 100) results.append(el("li", "empty", `And ${hits.length - 100} more.`));
}

/** "12 in 14 days" next to each boosted or muted keyword. */
async function showKeywordCounts() {
  const counts = document.querySelectorAll(".chip-count[data-keyword]");
  if (!counts.length) return;
  let data;
  try {
    data = await loadTesterItems();
  } catch { return; }
  for (const span of counts) {
    const n = data.items.filter((i) => T.firstMatch([span.dataset.keyword], i.title, i.teaser)).length;
    span.textContent = ` ${n} in ${TESTER_DAYS} days`;
  }
}

function setupTester() {
  const input = $("tester-input");
  $("tester-form").addEventListener("submit", (e) => {
    e.preventDefault();
    runTester(input.value.trim());
  });
  const addTo = (list) => () => {
    const word = input.value.trim().replace(/\s+/g, " ");
    if (!word) { $("tester-status").textContent = "Type a keyword first."; return; }
    const words = state.draft.keywords[list];
    if (!words.some((w) => w.toLowerCase() === word.toLowerCase())) words.push(word);
    document.querySelector(`.word-list[data-list="keywords.${list}"]`)?.redraw();
    changed();
    $("tester-status").textContent = `Added “${word}” to ${list} keywords (unsaved).`;
  };
  $("tester-boost").addEventListener("click", addTo("boosted"));
  $("tester-mute").addEventListener("click", addTo("muted"));
}

/* ---------- Start ---------- */

async function init() {
  const [meta, schema] = await Promise.all([getJson("config.json"), getJson("config.schema.json")]);
  state.schema = schema;
  state.meta = meta;
  state.published = meta.config;
  try {
    state.status = (await getJson(`${DATA}/status.json`)).sources;
  } catch { /* no run yet */ }

  const draft = loadDraft();
  state.draft = draft ? draft.config : T.clone(state.published);
  if (draft && !T.equal(draft.config, state.published)) {
    const note = $("draft-note");
    note.textContent = draft.base === meta.commit
      ? "Restored your unsaved draft from this browser."
      : "Restored your unsaved draft. The published config has changed since you started it, so check the list below. Discard changes to start again from the published config.";
    note.hidden = false;
  }

  setupDisplay();
  renderForm();
  const form = $("config-form");
  form.addEventListener("input", onEdit);
  form.addEventListener("change", onEdit);
  form.addEventListener("submit", (e) => e.preventDefault());
  setupSaving();
  setupTester();
  update();
}

init().catch((err) => {
  $("change-count").textContent = `The settings could not be loaded (${err.message}). Run python -m dailybrief export-config first.`;
});
