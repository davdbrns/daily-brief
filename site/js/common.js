/* Daily Brief: helpers shared by every page.
 * Feed content is untrusted: everything goes in with textContent, and only
 * http(s) links are ever turned into anchors. */
"use strict";

const TZ = "Europe/Berlin";
const DATA = "data";
const LANGUAGES = { de: "German", en: "English" };
const PAYWALL = { free: "Free", partial: "Some articles paywalled", hard: "Paywall", unknown: "Paywall unknown" };
const STORE = { read: "dailybrief.read", saved: "dailybrief.saved", theme: "dailybrief.theme", size: "dailybrief.textsize" };

const $ = (id) => document.getElementById(id);

/* ---------- DOM and URLs ---------- */

function safeUrl(value) {
  try {
    const url = new URL(value);
    return url.protocol === "https:" || url.protocol === "http:" ? url.href : null;
  } catch {
    return null;
  }
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}

/** An external link that opens in a new tab, or plain text if the URL is not http(s). */
function link(href, text) {
  const url = safeUrl(href);
  if (!url) return el("span", null, text);
  const a = el("a", null, text);
  a.href = url;
  a.target = "_blank";
  a.rel = "noopener noreferrer";
  return a;
}

/** A link inside this site (same tab). Only relative paths are accepted. */
function pageLink(href, text) {
  const a = el("a", null, text);
  if (/^[\w./?=&#-]*$/.test(href) && !href.includes("//")) a.href = href;
  return a;
}

async function getJson(path) {
  const res = await fetch(path, { cache: "no-cache" });
  if (!res.ok) throw new Error(`${path}: HTTP ${res.status}`);
  return res.json();
}

/* ---------- Dates (always absolute, always Europe/Berlin) ---------- */

const dateTimeFmt = new Intl.DateTimeFormat("en-GB", {
  timeZone: TZ, weekday: "short", day: "numeric", month: "short", year: "numeric",
  hour: "2-digit", minute: "2-digit", timeZoneName: "short",
});
const longDateFmt = new Intl.DateTimeFormat("en-GB", {
  timeZone: TZ, weekday: "long", day: "numeric", month: "long", year: "numeric",
});
const dayFmt = new Intl.DateTimeFormat("en-GB", { timeZone: "UTC", weekday: "short", day: "numeric", month: "short", year: "numeric" });

/** "Tue, 29 Dec 2026, 15:27 CET". Keeps "15:27 CET" together so the zone never wraps alone. */
function absolute(iso) {
  return dateTimeFmt.format(new Date(iso)).replace(" at ", ", ").replace(/ (\S+)$/, "\u00a0$1");
}

/** "Tuesday, 29 December 2026" for an edition date (YYYY-MM-DD). */
function longDate(date) {
  return longDateFmt.format(new Date(`${date}T12:00:00Z`));
}

/** "Tue, 29 Dec 2026" for an edition date. */
function shortDate(date) {
  return dayFmt.format(new Date(`${date}T12:00:00Z`));
}

function todayInBerlin() {
  return new Intl.DateTimeFormat("en-CA", { timeZone: TZ }).format(new Date());
}

/** Relative time is only an extra, and only for today's edition. */
function relative(iso, isToday) {
  if (!isToday) return "";
  const minutes = Math.round((Date.now() - new Date(iso)) / 60000);
  if (minutes < 0) return "";
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  return hours < 48 ? `${hours} h ago` : `${Math.round(hours / 24)} days ago`;
}

function timeEl(iso, prefix = "") {
  const t = el("time", null, prefix + absolute(iso));
  t.dateTime = iso;
  return t;
}

/* ---------- Browser storage ---------- */

function readJsonStore(key, fallback) {
  try {
    const value = JSON.parse(localStorage.getItem(key));
    return value ?? fallback;
  } catch {
    return fallback;
  }
}
function writeJsonStore(key, value) {
  try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* storage may be full or disabled */ }
}

const readMarks = {
  all: () => new Set(readJsonStore(STORE.read, [])),
  add(id) {
    const set = this.all();
    set.add(id);
    writeJsonStore(STORE.read, [...set].slice(-5000));
  },
};

/** Saved items keep a full copy, so the Saved page works without loading any edition. */
const savedItems = {
  all() {
    const value = readJsonStore(STORE.saved, {});
    return value && !Array.isArray(value) && typeof value === "object" ? value : {};
  },
  has(id) { return id in this.all(); },
  toggle(id, item) {
    const all = this.all();
    if (id in all) delete all[id];
    else all[id] = { ...item, saved_at: new Date().toISOString() };
    writeJsonStore(STORE.saved, all);
    return id in all;
  },
  replace(all) { writeJsonStore(STORE.saved, all); },
};

function applyDisplaySettings() {
  try {
    const theme = localStorage.getItem(STORE.theme);
    if (theme === "light" || theme === "dark") document.documentElement.dataset.theme = theme;
    const size = Number(localStorage.getItem(STORE.size));
    if (size >= 0.85 && size <= 1.4) document.documentElement.style.setProperty("--text-scale", size);
  } catch { /* storage may be disabled */ }
}

/* ---------- Items ---------- */

function metaLine(parts) {
  const p = el("p", "meta");
  parts.filter(Boolean).forEach((part, i) => {
    if (i) p.append(el("span", "sep", "·"));
    p.append(part);
  });
  return p;
}

/** Source · date and time · language · paywall. The same order on every page. */
function storyMeta(story, isToday = false) {
  let time = el("span", null, "time not provided");
  if (story.published) {
    time = el("span");
    time.append(timeEl(story.published));
    const rel = relative(story.published, isToday);
    if (rel) time.append(el("span", "rel", ` (${rel})`));
  }
  return metaLine([
    el("span", "source", story.source),
    time,
    el("span", null, LANGUAGES[story.language] || story.language || "language unknown"),
    el("span", null, PAYWALL[story.paywall] || PAYWALL.unknown),
  ]);
}

function labelLine(className, label, text) {
  const p = el("p", className);
  p.append(el("b", null, `${label}: `), text || "not recorded");
  return p;
}

function headline(item) {
  const h = el("h3", "headline");
  h.append(link(item.link, item.title));
  return h;
}

/** Story or paper id used for read marks and saving. */
function itemId(item) {
  return item.kind === "paper" ? `paper-${item.arxiv_id || item.link}` : item.id;
}

/** Adds the Read flag and the Save button; `snapshot` is what gets stored when saved. */
function bindReadAndSave(node, item, snapshot, onChange) {
  const id = itemId(item);
  const anchor = node.querySelector(".headline a");
  const markRead = () => {
    if (node.classList.contains("is-read")) return;
    node.classList.add("is-read");
    node.querySelector(".meta").append(el("span", "sep", "·"), el("span", "read-flag", "Read"));
  };
  if (readMarks.all().has(id)) markRead();
  anchor?.addEventListener("click", () => { readMarks.add(id); markRead(); });

  const save = el("button", "save");
  save.type = "button";
  const show = (on) => {
    save.setAttribute("aria-pressed", String(on));
    save.textContent = on ? "Saved" : "Save";
  };
  show(savedItems.has(id));
  save.addEventListener("click", () => {
    show(savedItems.toggle(id, snapshot));
    onChange?.();
  });
  node.append(save);
}

/**
 * Render a news story.
 * opts.lead: list each outlet's headline; opts.isToday: show relative times;
 * opts.edition: show which edition it appeared in (search, Saved); opts.onChange: after Save toggles.
 */
function renderStory(story, opts = {}) {
  const item = { ...story, kind: "story" };
  const node = el("article", "story");
  node.append(headline(item), storyMeta(item, opts.isToday));
  if (story.teaser) node.append(el("p", "teaser", story.teaser));
  if (opts.edition) {
    const p = el("p", "edition-ref");
    p.append("In the edition of ", pageLink(`./?date=${story.date}`, shortDate(story.date)));
    node.append(p);
  }
  node.append(labelLine("why", "Why", story.reason));

  const others = (story.also || []).filter((o) => safeUrl(o.link));
  if (others.length && opts.lead) {
    // The lead lists each outlet's own headline, so you can compare framing.
    const list = el("ul", "coverage");
    list.setAttribute("aria-label", "Other reports on this story");
    for (const o of others) {
      const li = el("li");
      li.append(el("span", "source", o.source), " ", link(o.link, o.title || "article"));
      list.append(li);
    }
    node.append(list);
  } else if (others.length || safeUrl(story.discussion)) {
    const also = el("p", "also");
    if (others.length) {
      also.append("Also covered by ");
      others.forEach((o, i) => {
        if (i) also.append(", ");
        also.append(link(o.link, o.source));
      });
    }
    if (safeUrl(story.discussion) && story.discussion !== story.link) {
      if (others.length) also.append(" · ");
      also.append(link(story.discussion, "Discussion on Hacker News"));
    }
    node.append(also);
  }

  const snapshot = { ...item, teaser: undefined, date: story.date || opts.date };
  bindReadAndSave(node, item, snapshot, opts.onChange);
  return node;
}

/** Render a paper: Preprint label, arXiv ID, submission date, authors, score, score source, retrieval date. */
function renderPaper(paper, opts = {}) {
  const item = { ...paper, kind: "paper" };
  const node = el("article", "story paper");
  node.append(headline(item));
  node.append(metaLine([
    el("span", "source", paper.preprint ? "Preprint" : paper.venue || "Paper"),
    paper.arxiv_id ? el("span", null, `arXiv ${paper.arxiv_id}`) : null,
    paper.submitted ? timeEl(paper.submitted, "submitted ") : el("span", null, "submission time not provided"),
    el("span", null, paper.category || paper.venue || "category not provided"),
  ]));

  const authors = paper.authors || [];
  const names = authors.slice(0, 4).join(", ") + (authors.length > 4 ? ` and ${authors.length - 4} more` : "");
  node.append(el("p", "authors", names || "authors not provided"));

  const score = el("p", "score", `${paper.score == null ? "No score" : `Score ${paper.score}`} · ${paper.score_source} · retrieved `);
  score.append(timeEl(paper.retrieved));
  node.append(score);
  if (opts.edition) {
    const p = el("p", "edition-ref");
    p.append(`${paper.group || "Papers"}, edition of `, pageLink(`./?date=${paper.date}`, shortDate(paper.date)));
    node.append(p);
  }
  node.append(labelLine("why", "Why", paper.reason));
  bindReadAndSave(node, item, { ...item, date: paper.date || opts.date, group: paper.group || opts.group }, opts.onChange);
  return node;
}

function renderItem(item, opts) {
  return item.kind === "paper" ? renderPaper(item, opts) : renderStory(item, opts);
}

/* ---------- Calendar ---------- */

const MONTH_FMT = new Intl.DateTimeFormat("en-GB", { timeZone: "UTC", month: "long", year: "numeric" });

/**
 * A month grid. Days with an edition are links; other days are plain text and stay visibly empty.
 * `dates` are YYYY-MM-DD strings; `current` is the selected date.
 */
function renderCalendar(container, dates, current) {
  const available = new Set(dates);
  let [year, month] = (current || dates.at(-1)).split("-").map(Number);
  const first = dates[0].slice(0, 7);
  const last = dates.at(-1).slice(0, 7);

  const draw = () => {
    container.replaceChildren();
    const key = `${year}-${String(month).padStart(2, "0")}`;
    const head = el("div", "cal-head");
    const prev = el("button", "cal-step", "‹");
    prev.type = "button";
    prev.setAttribute("aria-label", "Previous month");
    prev.disabled = key <= first;
    const next = el("button", "cal-step", "›");
    next.type = "button";
    next.setAttribute("aria-label", "Next month");
    next.disabled = key >= last;
    const title = el("p", "cal-title", MONTH_FMT.format(new Date(Date.UTC(year, month - 1, 1))));
    title.setAttribute("aria-live", "polite");
    head.append(prev, title, next);

    const grid = el("table", "cal-grid");
    const weekdays = el("tr");
    for (const d of ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"]) weekdays.append(el("th", null, d));
    const thead = el("thead");
    thead.append(weekdays);
    grid.append(thead);
    const body = el("tbody");
    const offset = (new Date(Date.UTC(year, month - 1, 1)).getUTCDay() + 6) % 7;
    const days = new Date(Date.UTC(year, month, 0)).getUTCDate();
    let row = el("tr");
    for (let i = 0; i < offset; i++) row.append(el("td"));
    for (let day = 1; day <= days; day++) {
      const date = `${key}-${String(day).padStart(2, "0")}`;
      const cell = el("td");
      if (available.has(date)) {
        const a = pageLink(`./?date=${date}`, String(day));
        a.setAttribute("aria-label", `Edition of ${longDate(date)}`);
        if (date === current) { a.setAttribute("aria-current", "date"); cell.className = "is-current"; }
        cell.append(a);
        cell.classList.add("has-edition");
      } else {
        cell.append(el("span", null, String(day)));
        cell.title = "No edition";
        cell.classList.add("no-edition");
      }
      row.append(cell);
      if ((offset + day) % 7 === 0) { body.append(row); row = el("tr"); }
    }
    if (row.children.length) body.append(row);
    grid.append(body);
    container.append(head, grid, el("p", "cal-legend", "Underlined days have an edition. Days without one stay empty."));

    prev.addEventListener("click", () => { month -= 1; if (month < 1) { month = 12; year -= 1; } draw(); container.querySelector(".cal-step").focus(); });
    next.addEventListener("click", () => { month += 1; if (month > 12) { month = 1; year += 1; } draw(); container.querySelectorAll(".cal-step")[1].focus(); });
  };
  draw();
}

applyDisplaySettings();
