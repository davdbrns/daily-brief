/* Daily Brief: config logic for the settings page, without any DOM.
 * Runs in the browser (window.ConfigTools) and in Node (require), so the tests can
 * check it against the Python fetcher: same validity, same YAML, same keyword matches. */
(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.ConfigTools = api;
})(typeof self !== "undefined" ? self : this, () => {
  "use strict";

  const isObject = (v) => v !== null && typeof v === "object" && !Array.isArray(v);
  const clone = (v) => JSON.parse(JSON.stringify(v));
  const equal = (a, b) => JSON.stringify(a) === JSON.stringify(b);

  /* ---------- Paths ---------- */

  function getAt(obj, path) {
    return path.reduce((v, k) => (v == null ? undefined : v[k]), obj);
  }

  /** Set a value; `undefined` deletes the key (an emptied optional field). */
  function setAt(obj, path, value) {
    const parent = getAt(obj, path.slice(0, -1));
    const key = path.at(-1);
    if (value === undefined && !Array.isArray(parent)) delete parent[key];
    else parent[key] = value;
  }

  /** The schema node that describes `path` in a config. */
  function schemaAt(schema, path) {
    let node = schema;
    for (const key of path) {
      if (!node) return undefined;
      if (node.type === "array" || node.items) node = node.items;
      else if (node.properties && key in node.properties) node = node.properties[key];
      else if (isObject(node.additionalProperties)) node = node.additionalProperties;
      else return undefined;
    }
    return node;
  }

  /* ---------- Validation (the JSON Schema subset config.schema.json uses) ---------- */

  /** Every validation keyword this file understands; a test fails if the schema uses another. */
  const SUPPORTED_KEYWORDS = [
    "$schema", "$id", "title", "description", "default", "type", "properties", "required",
    "additionalProperties", "items", "enum", "minimum", "maximum", "minLength", "maxLength",
    "pattern", "minItems", "uniqueItems",
  ];

  const TYPE_NAMES = { integer: "a whole number", number: "a number", string: "text", boolean: "yes or no", array: "a list", object: "a group of settings" };

  function hasType(value, type) {
    switch (type) {
      case "integer": return Number.isInteger(value);
      case "number": return typeof value === "number" && Number.isFinite(value);
      case "string": return typeof value === "string";
      case "boolean": return typeof value === "boolean";
      case "array": return Array.isArray(value);
      case "object": return isObject(value);
      default: return true;
    }
  }

  function schemaErrors(schema, value, path = [], errors = []) {
    const add = (message, at = path) => errors.push({ path: at, message });
    if (schema.enum && !schema.enum.includes(value)) {
      const titles = schema["x-enum-titles"];
      add(`must be one of: ${schema.enum.map((v) => (titles ? titles[v] : v)).join(", ")}`);
      return errors;
    }
    if (schema.type && !hasType(value, schema.type)) {
      add(`must be ${TYPE_NAMES[schema.type] || schema.type}`);
      return errors;
    }
    if (typeof value === "number") {
      if (schema.minimum !== undefined && value < schema.minimum) add(`must be at least ${schema.minimum}`);
      if (schema.maximum !== undefined && value > schema.maximum) add(`must be at most ${schema.maximum}`);
    }
    if (typeof value === "string") {
      const length = [...value].length;
      if (schema.minLength !== undefined && length < schema.minLength) {
        add(schema.minLength === 1 ? "must not be empty" : `must be at least ${schema.minLength} characters`);
      }
      if (schema.maxLength !== undefined && length > schema.maxLength) add(`must be at most ${schema.maxLength} characters`);
      if (schema.pattern && !new RegExp(schema.pattern, "u").test(value)) {
        add(schema["x-pattern-hint"] ? `must be ${schema["x-pattern-hint"]}` : `must match ${schema.pattern}`);
      }
    }
    if (Array.isArray(value)) {
      if (schema.minItems !== undefined && value.length < schema.minItems) add(`needs at least ${schema.minItems} entr${schema.minItems === 1 ? "y" : "ies"}`);
      if (schema.uniqueItems) {
        const seen = new Set();
        for (const item of value) {
          const key = JSON.stringify(item);
          if (seen.has(key)) add(`lists ${typeof item === "string" ? `“${item}”` : "an entry"} twice`);
          seen.add(key);
        }
      }
      if (schema.items) value.forEach((item, i) => schemaErrors(schema.items, item, [...path, i], errors));
    }
    if (isObject(value)) {
      for (const key of schema.required || []) if (!(key in value)) add("is required", [...path, key]);
      for (const [key, child] of Object.entries(value)) {
        if (schema.properties && key in schema.properties) schemaErrors(schema.properties[key], child, [...path, key], errors);
        else if (schema.additionalProperties === false) add(`has an unknown setting “${key}”`);
        else if (isObject(schema.additionalProperties)) schemaErrors(schema.additionalProperties, child, [...path, key], errors);
      }
    }
    return errors;
  }

  /** The same cross-field checks as dailybrief/config.py `problems()`. */
  function crossErrors(config) {
    const errors = [];
    const dupes = (list, name) => {
      const ids = list.map((x) => x.id);
      ids.forEach((id, i) => {
        if (ids.indexOf(id) !== i) errors.push({ path: [name, i, "id"], message: `uses the ID “${id}” a second time` });
      });
    };
    dupes(config.sections, "sections");
    dupes(config.sources, "sources");
    const sectionIds = new Set(config.sections.map((s) => s.id));
    config.sources.forEach((s, i) => {
      if (!sectionIds.has(s.section)) errors.push({ path: ["sources", i, "section"], message: `refers to section “${s.section}”, which does not exist` });
    });
    const rising = config.papers.rising;
    if (rising.min_age_days >= rising.max_age_days) {
      errors.push({ path: ["papers", "rising", "min_age_days"], message: "must be smaller than the maximum age" });
    }
    const boosted = new Set(config.keywords.boosted.map((k) => k.toLowerCase()));
    for (const k of config.keywords.muted) {
      if (boosted.has(k.toLowerCase())) errors.push({ path: ["keywords", "muted"], message: `“${k}” is both boosted and muted` });
    }
    return errors;
  }

  /** All problems as {path, message}. Cross-field checks run only once the basic shape is right, like the fetcher. */
  function validate(schema, config) {
    const errors = schemaErrors(schema, config);
    return errors.length ? errors : crossErrors(config);
  }

  /* ---------- Defaults ---------- */

  /** Put every setting that has a default back to it. Lists you build (sources, sections, queries) are kept. */
  function applyDefaults(schema, config) {
    const out = clone(config);
    const walk = (node, value) => {
      if (!node.properties || !isObject(value)) return;
      for (const [key, child] of Object.entries(node.properties)) {
        if ("default" in child) value[key] = clone(child.default);
        else if (child.type === "object") walk(child, value[key]);
      }
    };
    walk(schema, out);
    return out;
  }

  /** A new list entry: defaults where there are any, empty values for the rest of the required fields. */
  function newItem(itemSchema, choices = {}) {
    const item = {};
    for (const [key, prop] of Object.entries(itemSchema.properties)) {
      if (prop["x-choices-from"] && choices[prop["x-choices-from"]]?.length) item[key] = choices[prop["x-choices-from"]][0];
      else if ("default" in prop) item[key] = clone(prop.default);
      else if (!(itemSchema.required || []).includes(key)) continue;
      else if (prop.enum) item[key] = prop.enum[0];
      else if (prop.type === "boolean") item[key] = false;
      else if (prop.type === "integer" || prop.type === "number") item[key] = prop.minimum ?? 0;
      else item[key] = "";
    }
    return item;
  }

  /* ---------- Labels and the change summary ---------- */

  function humanize(key) {
    const text = String(key).replace(/_/g, " ");
    return text.charAt(0).toUpperCase() + text.slice(1);
  }

  function itemLabel(listSchema, item, index) {
    const field = listSchema["x-label-from"];
    const label = field && isObject(item) ? item[field] : null;
    return label ? String(label) : `${humanize(listSchema["x-item-name"] || "entry")} ${index + 1}`;
  }

  function show(value, schema) {
    if (value === undefined) return "(empty)";
    if (schema?.["x-enum-titles"] && value in schema["x-enum-titles"]) return schema["x-enum-titles"][value];
    if (typeof value === "boolean") return value ? "yes" : "no";
    if (typeof value === "string") return `“${value}”`;
    if (Array.isArray(value)) return value.length ? value.join(", ") : "(none)";
    return String(value);
  }

  /** Human-readable differences between two configs, e.g. "Sources › heise › Show teaser: no → yes". */
  function diff(schema, before, after) {
    const out = [];
    const walk = (node, a, b, labels, path) => {
      const where = labels.join(" › ");
      if (equal(a, b)) return;
      if (node?.type === "array" && node.items?.type === "object" && Array.isArray(a) && Array.isArray(b)) {
        const keyOf = (item, i) => (isObject(item) && (item.id ?? item.label)) || `#${i}`;
        const left = new Map(a.map((x, i) => [keyOf(x, i), x]));
        const right = new Map(b.map((x, i) => [keyOf(x, i), x]));
        b.forEach((item, i) => {
          const k = keyOf(item, i);
          if (!left.has(k)) out.push({ path: [...path, i], text: `${where}: added “${itemLabel(node, item, i)}”` });
          else walk(node.items, left.get(k), item, [...labels, itemLabel(node, item, i)], [...path, i]);
        });
        a.forEach((item, i) => {
          if (!right.has(keyOf(item, i))) out.push({ path, text: `${where}: removed “${itemLabel(node, item, i)}”` });
        });
        const common = (list, other) => list.map(keyOf).filter((k) => other.has(k));
        if (!equal(common(a, right), common(b, left))) out.push({ path, text: `${where}: order changed` });
        return;
      }
      if (Array.isArray(a) && Array.isArray(b)) {
        const added = b.filter((x) => !a.includes(x));
        const removed = a.filter((x) => !b.includes(x));
        if (added.length) out.push({ path, text: `${where}: added ${added.map((x) => `“${x}”`).join(", ")}` });
        if (removed.length) out.push({ path, text: `${where}: removed ${removed.map((x) => `“${x}”`).join(", ")}` });
        if (!added.length && !removed.length) out.push({ path, text: `${where}: order changed` });
        return;
      }
      if (isObject(a) && isObject(b)) {
        for (const key of new Set([...Object.keys(a), ...Object.keys(b)])) {
          const child = node?.properties?.[key] ?? (isObject(node?.additionalProperties) ? node.additionalProperties : undefined);
          const label = child?.title && node?.properties?.[key] ? child.title : key;
          walk(child, a[key], b[key], [...labels, label], [...path, key]);
        }
        return;
      }
      out.push({ path, text: `${where}: ${show(a, node)} → ${show(b, node)}` });
    };
    walk(schema, before, after, [], []);
    return out;
  }

  /* ---------- Reading time ---------- */

  const WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"];

  /**
   * The longest an edition can get with these settings, in minutes: every section full, a teaser on every
   * story that could have one. `withRising` applies on the days Rising in CS appears.
   */
  function estimate(config) {
    const ed = config.edition;
    const r = ed.reading;
    const enabled = config.sources.filter((s) => s.enabled);
    const teaserSources = (sectionIds) => enabled.filter((s) => s.teaser_allowed && sectionIds.includes(s.section)).length;
    const frontSections = config.sections.filter((s) => s.front_page).map((s) => s.id);

    let stories = ed.front_page.size;
    let teasers = Math.min(ed.front_page.size, teaserSources(frontSections) * ed.front_page.max_per_source);
    for (const section of config.sections) {
      stories += section.limit;
      teasers += Math.min(section.limit, teaserSources([section.id]) * ed.max_per_source_in_section);
    }
    const p = config.papers;
    const papers = (p.my_field.enabled ? p.my_field.limit : 0) + (p.trending.enabled ? p.trending.limit : 0);
    const rising = p.rising.enabled ? p.rising.limit : 0;
    const base = stories * r.seconds_per_story + teasers * r.seconds_per_teaser + papers * r.seconds_per_paper;
    const minutes = (s) => Math.max(1, Math.ceil(s / 60));
    const risingDays = WEEKDAYS.filter((d) => p.rising.weekdays.includes(d));
    return {
      stories, teasers, papers, rising, risingDays,
      minutes: minutes(base),
      withRising: minutes(base + rising * r.seconds_per_paper),
    };
  }

  function describeEstimate(e) {
    const days = e.risingDays.map(humanize);
    if (!e.rising || !days.length || e.withRising === e.minutes) return `at most ${e.minutes} min`;
    if (days.length === 7) return `at most ${e.withRising} min`;
    const list = days.length === 1 ? days[0] : `${days.slice(0, -1).join(", ")} and ${days.at(-1)}`;
    return `at most ${e.minutes} min (${e.withRising} min on ${list})`;
  }

  /* ---------- Keywords (same rules as dailybrief/text.py KeywordMatcher) ---------- */

  // Python's \w for text: letters, digits/numbers and underscore.
  const WORD = "[\\p{L}\\p{N}_]";
  const escapeRe = (s) => s.replace(/[.*+?^${}()|[\]\\/]/g, "\\$&");

  function keywordPattern(keyword, flags = "iu") {
    const words = keyword.trim().split(/\s+/).map(escapeRe);
    return new RegExp(`(?<!${WORD})${words.join("\\s+")}(?!${WORD})`, flags);
  }

  function firstMatch(keywords, ...texts) {
    const joined = texts.filter(Boolean).join(" \n ");
    for (const keyword of keywords) {
      if (keyword.trim() && keywordPattern(keyword).test(joined)) return keyword;
    }
    return null;
  }

  /* ---------- YAML output ---------- */

  const RESERVED = /^(?:true|false|yes|no|on|off|y|n|null|~)$/i;
  const PLAIN = /^[\p{L}\p{N}][\p{L}\p{N} ._/()\-:~?=&+,'’“”–]*$/u;

  /** Plain YAML where that is unambiguous, otherwise a JSON string (valid YAML). */
  function scalar(value, flow = false) {
    if (value === null || value === undefined) return "null";
    if (typeof value !== "string") return String(value);
    const plain = value === value.trim() && !RESERVED.test(value) && !/^[\d.+-]/.test(value)
      && (flow ? /^[\p{L}\p{N}_.-]+$/u.test(value) : PLAIN.test(value) && !/:(\s|$)/.test(value));
    return plain ? value : JSON.stringify(value);
  }

  const keyText = (k) => (/^[A-Za-z0-9_.-]+$/.test(k) && !RESERVED.test(k) ? k : JSON.stringify(k));

  function emit(key, value, indent) {
    const pad = " ".repeat(indent);
    const head = `${pad}${keyText(key)}:`;
    if (Array.isArray(value)) {
      if (!value.length) return [`${head} []`];
      if (value.every((v) => !isObject(v) && !Array.isArray(v))) {
        const flow = `${head} [${value.map((v) => scalar(v, true)).join(", ")}]`;
        if (flow.length <= 100) return [flow];
        return [head, ...value.map((v) => `${pad}  - ${scalar(v)}`)];
      }
      const lines = [head];
      for (const item of value) {
        const body = Object.entries(item).flatMap(([k, v]) => emit(k, v, indent + 4));
        body[0] = `${pad}  - ${body[0].trimStart()}`;
        lines.push(...body);
      }
      return lines;
    }
    if (isObject(value)) {
      const entries = Object.entries(value);
      if (!entries.length) return [`${head} {}`];
      return [head, ...entries.flatMap(([k, v]) => emit(k, v, indent + 2))];
    }
    return [`${head} ${scalar(value)}`];
  }

  function wrap(text, width = 96) {
    const lines = [];
    let line = "";
    for (const word of text.split(/\s+/)) {
      if (line && line.length + word.length + 1 > width) { lines.push(line); line = word; } else line = line ? `${line} ${word}` : word;
    }
    if (line) lines.push(line);
    return lines;
  }

  /** config.yaml text. Comments come from the schema, so the file stays explained. */
  function toYaml(schema, config) {
    const lines = [
      "# Daily Brief configuration.",
      "# Every adjustable value lives here and is validated against config.schema.json",
      "# by the fetcher, by CI and by the settings page. Changes apply from the next edition.",
      "# Written by the settings page; comments come from the schema's descriptions.",
    ];
    for (const [key, value] of Object.entries(config)) {
      lines.push("");
      const node = schema.properties?.[key];
      if (node?.description) lines.push(...wrap(node.description).map((l) => `# ${l}`));
      lines.push(...emit(key, value, 0));
    }
    return `${lines.join("\n")}\n`;
  }

  return {
    SUPPORTED_KEYWORDS, clone, equal, getAt, setAt, schemaAt, validate, applyDefaults, newItem,
    humanize, itemLabel, diff, estimate, describeEstimate, keywordPattern, firstMatch, toYaml,
  };
});
