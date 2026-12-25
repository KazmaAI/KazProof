// The settings of a project, for people who do not know the form of its file. The program checks every change before it is written, and nothing here knows its rules.
import { layouts, told as pairsOf } from "../pairs.js";
import { setting } from "../judged.js";
const TABS = ["pairs", "languages", "words", "sources", "rules", "limits", "permissions", "text"];
const ROLES = ["publication", "obligation", "behavior", "translation", "measurement"], SEVERITIES = ["Critical", "High", "Medium", "Low"];
const MEGA = 1024 * 1024;
const drafts = new Map(), saved = new Map(); // what was typed and not saved, and what the last saving said, by project and part
const own = new Map(); // the digest of a file that this page changed, and the one after it

export const day = (time) => time.slice(0, 10);
const minute = (time) => `${time.slice(0, 10)} ${time.slice(11, 16)} UTC`;
// A sentence of the program. It is always in English, so words of the window stand above it.
export const elsewhere = (problem) => ["gone", "earlier", "stopped"].includes(problem.kind); // The window says these itself.
export const program = (app, message) => app.parts.program(message);
export const listed = (app, values) => new Intl.ListFormat(app.language, { type: "conjunction" }).format(values);
export const tongue = (app, tag) => { try { return new Intl.DisplayNames([app.language], { type: "language" }).of(tag); } catch { return tag; } };
const lines = (text) => [...new Set((text ?? "").split("\n").map((x) => x.trim()).filter(Boolean))];
const shown = (values) => (values ?? []).map((x) => x.split(/\s+/).join(" ").trim()).join("\n");
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const copy = (value) => JSON.parse(JSON.stringify(value));
const right = (tag) => /^(ar|fa|he|ur|ps|yi|dv|ckb|sd|ug)\b/i.test(tag);
const place = (app, part = "") => `/project/${app.project}/settings${part ? `/${part}` : ""}`;

window.addEventListener("beforeunload", (event) => { if ([...drafts.values()].some((x) => !same(x.first, x.values))) event.preventDefault(); });

// Changes of values, as `kazproof settings change --edit` takes them ------------------------

const set = (at, now, value) => same(now ?? null, value) ? [] : value === null ? [{ at, remove: true }] : [{ at, to: value }];
const list = (at, before, after) => same(lines(before), lines(after)) ? [] : [lines(after).length ? { at, to: lines(after) } : { at, remove: true }];

function byLanguage(at, before, after) { // a table with a list for each language
  const had = Object.keys(before).filter((x) => lines(before[x]).length), has = Object.keys(after).filter((x) => lines(after[x]).length);
  return had.length && !has.length ? [{ at, remove: true }] : [...new Set([...had, ...has])].flatMap((x) => list(`${at}.${x}`, before[x] ?? "", after[x] ?? ""));
}

function rowChanges(name, first, rows, changed, added) {
  const kept = new Map(rows.filter((x) => x.old).map((x) => [x.old, x]));
  return [...first.flatMap((was, i) => kept.has(was.old) ? changed(`${name}[${i}]`, was, kept.get(was.old)) : [{ at: `${name}[${i}]`, remove: true }]), ...rows.filter((x) => !x.old).map((x) => ({ at: name, add: added(x) }))];
}

// Somebody else changed the file. What was not touched here comes from there, and what was typed here stays.
function together(first, mine, theirs) {
  if (!Array.isArray(mine)) return Object.fromEntries(Object.keys({ ...theirs, ...mine }).map((k) => [k, same(first[k], mine[k]) ? theirs[k] : mine[k]]));
  const by = (rows) => new Map(rows.filter((x) => x.old).map((x) => [x.old, x])), was = by(first), own = by(mine), now = by(theirs);
  return [...theirs.filter((x) => own.has(x.old) || !was.has(x.old)).map((x) => own.has(x.old) && !same(own.get(x.old), was.get(x.old)) ? own.get(x.old) : x),
    ...mine.filter((x) => !x.old), ...mine.filter((x) => x.old && !now.has(x.old) && !same(x, was.get(x.old))).map((x) => ({ ...x, old: "" }))];
}

// Pieces of a form -------------------------------------------------------------------------

const typed = (row, key, touched) => ({ input: (e) => { row[key] = e.target.value; touched(); }, change: (e) => { row[key] = e.target.value; touched(); } });
const field = (app, name, node, told = true) => app.parts.field(app.t(`reports.set.${name}`), node, told ? app.t(`reports.set.${name}.hint`) : null);
const line = (app, row, key, touched, given = {}) => app.parts.input(row[key], { dir: "auto", ...given, on: typed(row, key, touched) });
const number = (app, row, key, touched, given = {}) => app.parts.input(row[key], { type: "number", min: "0", step: "1", class: "short", ...given, on: typed(row, key, touched) });
const choice = (app, row, key, touched, choices) => app.parts.select(choices, row[key], { on: typed(row, key, touched) });
const several = (app, row, key, touched, given = {}) => { const node = app.parts.el("textarea", { rows: String(Math.min(8, Math.max(2, lines(row[key]).length + 1))), dir: "ltr", spellcheck: "false", ...given, on: typed(row, key, touched) }); node.value = row[key] ?? ""; return node; };
const languages = (app, data, more = []) => [...new Set([...data.languages, ...more])].map((x) => [x, tongue(app, x)]);

function ticks(app, label, hint, choices, chosen, touched) {
  const { el } = app.parts;
  return el("fieldset", { class: "checks" }, el("legend", {}, label), el("p", { class: "muted" }, hint), choices.map((x) => el("label", {}, el("input", { type: "checkbox", value: x, checked: chosen.includes(x), on: { change: (e) => {
    if (e.target.checked) chosen.push(x); else chosen.splice(chosen.indexOf(x), 1);
    touched();
  } } }), " ", el("span", { dir: "auto" }, app.parts.source(x)))));
}

function rowBox(app, rows, row, name, draw, ...inside) {
  const { el, link } = app.parts;
  const away = link(app.t("reports.set.remove"), () => { rows.splice(rows.indexOf(row), 1); draw(true); }, { "aria-label": `${app.t("reports.set.remove")}: ${name}` });
  return el("fieldset", { class: "entry" }, el("legend", { dir: "auto" }, name), inside, el("div", { class: "row" }, away));
}

// The parts ---------------------------------------------------------------------------------

const wordRow = (x) => ({ old: x.id, id: x.id, names: Object.fromEntries(Object.entries(x.names).map(([k, v]) => [k, shown(v)])), more: ["avoid", "scope", "gender"].some((k) => k in x) });
const words = {
  read: (data) => (data.terms ?? []).map(wordRow),
  changes: (data, first, rows) => rowChanges("terms", first, rows, (at, was, now) => byLanguage(`${at}.names`, was.names, now.names),
    (x) => ({ ...(x.id ? { id: x.id } : {}), names: Object.fromEntries(Object.entries(x.names).filter(([, v]) => lines(v).length).map(([k, v]) => [k, lines(v)])) })),
  missing: (app, rows) => rows.some((x) => !Object.values(x.names).some((v) => lines(v).length)) ? app.t("reports.set.words.empty") : "",
  draw(app, data, rows, touched, draw) {
    const { el, button, muted, table, tag } = app.parts;
    const tongues = languages(app, data, rows.flatMap((x) => Object.keys(x.names)));
    const example = table([tongue(app, "en"), tongue(app, "ar")], [[el("bdi", { lang: "en" }, "record"), el("bdi", { lang: "ar" }, "سجل")], [el("bdi", { lang: "en" }, "parcel, parcels"), el("bdi", { lang: "ar" }, "طرد، طرود")]]);
    const name = (x) => lines(Object.values(x.names).join("\n"))[0] ?? app.t("reports.set.words.new");
    return [el("p", {}, app.t("reports.set.words.why")), el("details", { class: "more" }, el("summary", {}, app.t("reports.set.words.example")), example, muted(app.t("reports.set.words.forms"))),
      data.languages.length < 2 ? el("p", {}, tag(app.t("reports.set.words.alone"), "info")) : null,
      rows.length ? muted(app.t("reports.set.words.lines")) : el("p", {}, app.t("reports.set.words.none")),
      rows.map((x) => rowBox(app, rows, x, name(x), draw, el("div", { class: "columns" }, tongues.map(([tag, label]) => app.parts.field(label, several(app, x.names, tag, touched, { dir: right(tag) ? "rtl" : "ltr", lang: tag, spellcheck: "true" })))), x.more ? muted(app.t("reports.set.words.more")) : null)),
      button(app.t("reports.set.words.add"), () => { rows.push({ old: "", id: "", names: {} }); draw(true, "fieldset.entry:last-of-type textarea"); })];
  },
};

// Documents in two languages. What the names tell comes from the program, and so do all numbers.
const SEVERAL = ["publication", "translation", "behavior"]; // roles that can have versions
const pairRow = (x) => ({ old: x.id, id: x.id, source: x.source, versions: x.versions && x.versions !== x.source ? x.versions : "", pages: (x.pages ?? []).map((w) => ({ ...w })), names: { ...(x.names ?? {}) }, absent: Boolean(x.fallback), fallback: x.fallback ?? null, more: ["catalogs", "labels", "exceptions", "variables", "original", "languages", "review", "base", "content"].some((k) => k in x) });
const named_ = (x) => Object.fromEntries(Object.entries(x.names).map(([k, v]) => [k, v.trim()]).filter(([, v]) => v));
const ways = (x) => x.pages.map((w) => ({ from: w.from.trim(), to: w.to.trim() }));
const readers = (data, x) => (x.absent ? x.fallback ?? Object.fromEntries(data.languages.slice(1).map((l) => [l, data.languages[0]])) : null); // Without a version, people read the main language.
const some = (value) => (value && Object.keys(value).length ? value : null);
const pairs = {
  read: (data) => (data.translations ?? []).map(pairRow),
  changes: (data, first, rows) => [...(data.translations && !data.translations.length && rows.length ? [{ at: "translations", remove: true }] : []), ...rowChanges("translations", first, rows, (at, was, now) => [
    ...set(`${at}.source`, was.source, now.source), ...set(`${at}.versions`, was.versions || null, now.versions || null), ...(same(ways(was), ways(now)) ? [] : [now.pages.length ? { at: `${at}.pages`, to: ways(now) } : { at: `${at}.pages`, remove: true }]),
    ...set(`${at}.names`, some(named_(was)), some(named_(now))), ...set(`${at}.fallback`, some(readers(data, was)), some(readers(data, now)))],
  (x) => ({ source: x.source, ...(x.versions ? { versions: x.versions } : {}), pages: ways(x), ...(some(named_(x)) ? { names: named_(x) } : {}), ...(some(readers(data, x)) ? { fallback: readers(data, x) } : {}) }))],
  // The program adds what a source needs to read these documents in their language. What it refuses is told by the saving itself.
  whole: async (app, edits) => { try { return (await app.ask("settings.pairs", { project: app.project, edits: JSON.stringify(edits) })).tried.edits; } catch { return edits; } },
  missing: (app, rows) => rows.some((x) => !x.pages.length && !x.more || x.pages.some((w) => !w.from.trim() || !w.to.trim())) ? app.t("reports.set.pairs.empty") : "",
  draw(app, data, rows, touched, draw, file, act) {
    const { el, button, card, link, muted, primary, state } = app.parts, says = (name, values) => app.t(`reports.set.pairs.${name}`, values);
    if (data.languages.length < 2) return [el("p", {}, says("why")), el("p", {}, state("warn", says("alone"))), el("div", { class: "row" }, button(app.t("reports.set.tab.limits"), () => app.go(place(app, "limits"))))];
    const choices = data.sources.filter((x) => SEVERAL.includes(x.role)).map((x) => [x.id, app.parts.source(x.id)]), seen = el("div", { "aria-live": "polite" }, app.parts.busy(says("looking")));
    app.ask("settings.pairs", { project: app.project }).then((found) => {
      const { now, found: more } = found, open = rows.some((x) => !x.old);
      seen.replaceChildren(...[
        now.declared ? (now.rows.length ? null : el("p", {}, state("off", says("apart")))) : el("p", {}, state("warn", says("none"))),
        ...(now.rows.length ? pairsOf(app, now) : []),
        more ? card(el("h2", {}, says(now.rows.length ? "more" : "found")), ...pairsOf(app, more), el("div", { class: "row" }, (open ? button : primary)(says("take"), app.attempt(() => act({ edits: JSON.stringify(more.edits) }))), now.declared ? null : button(says("no"), app.attempt(() => act(null))))) : null,
        found.first ? el("p", {}, state("warn", says("first", { first: tongue(app, found.first), main: tongue(app, data.languages[0]) })), " ", link(app.t("reports.set.tab.languages"), () => app.go(place(app, "languages")))) : null,
        !more && !now.rows.length && !found.first ? muted(says("nothing")) : null, now.rows.length || more ? null : layouts(app)].flat().filter(Boolean));
    }).catch((problem) => seen.replaceChildren(el("p", {}, state("error", says("unseen"))), program(app, problem.message)));
    const way = (x, w) => el("div", { class: "row k-way" }, app.parts.field(says("from"), line(app, w, "from", touched, { dir: "ltr", spellcheck: "false" })), app.parts.field(says("to"), line(app, w, "to", touched, { dir: "ltr", spellcheck: "false" })), link(app.t("reports.set.remove"), () => { x.pages.splice(x.pages.indexOf(w), 1); draw(true); }, { "aria-label": `${app.t("reports.set.remove")}: ${w.from}` }));
    const result = el("div", { "aria-live": "polite" }), look = button(says("look"), app.attempt(async () => {
      const missing = pairs.missing(app, rows), edits = pairs.changes(data, pairs.read(data), rows);
      if (missing) { result.replaceChildren(el("p", {}, state("error", missing))); return; }
      try { const found = await app.ask("settings.pairs", { project: app.project, ...(edits.length ? { edits: JSON.stringify(edits) } : {}) }); result.replaceChildren(...pairsOf(app, found.tried ?? found.now)); }
      catch (problem) { result.replaceChildren(el("p", {}, state("error", app.t("reports.set.refused"))), program(app, problem.message)); }
    }));
    const box = (x) => rowBox(app, rows, x, x.id || says("new"), draw, el("div", { class: "columns" }, field(app, "pairs.source", choice(app, x, "source", touched, choices)), field(app, "pairs.versions", choice(app, x, "versions", touched, [["", says("same")], ...choices.filter(([id]) => id !== x.source)]))),
      x === rows[0] || !x.old ? muted(says("signs")) : null, x.pages.map((w) => way(x, w)), el("div", { class: "row" }, button(says("way"), () => { x.pages.push({ from: "", to: "" }); draw(true); })),
      el("div", { class: "columns" }, data.languages.map((l) => app.parts.field(says("name", { language: tongue(app, l) }), line(app, x.names, l, touched, { placeholder: l, dir: "auto" })))), x === rows[0] || !x.old ? muted(says("names")) : null,
      app.parts.check(says("absent"), x.absent, (on) => { x.absent = on; touched(); }), x.more ? muted(app.t("reports.set.words.more")) : null);
    return [el("p", {}, says("why")), seen, app.parts.head(says("rows")), rows.length ? null : muted(says("rows.none")), rows.map(box),
      el("div", { class: "row" }, button(says("add"), () => { rows.push({ old: "", id: "", source: choices[0]?.[0] ?? "", versions: "", pages: [{ from: "{lang}/{page}.docx", to: "{lang}/{page}.docx" }], names: {}, absent: false, fallback: null }); draw(true, "fieldset.entry:last-of-type select"); }), rows.length ? look : null), result];
  },
};

const NUMBERS = ["max_pages", "max_age_days"], LISTS = ["include", "exclude", "readers"];
const sourceRow = (x) => ({ old: x.id, id: x.id, kind: x.kind, address: x.address ?? "", elsewhere: x.elsewhere === true, root: x.root ?? "", role: x.role, approval: x.approval ?? "unstated", owner: x.owner ?? "", language: x.language ?? "",
  locales: Object.fromEntries(Object.entries(x.locales ?? {}).map(([k, v]) => [k, v.join("\n")])), size: x.max_file_bytes ? String(Math.round(x.max_file_bytes / MEGA * 1000) / 1000) : "",
  ...Object.fromEntries(LISTS.map((k) => [k, (x[k] ?? []).join("\n")])), ...Object.fromEntries(NUMBERS.map((k) => [k, x[k] === undefined ? "" : String(x[k])])) });
const whole = (text) => text === "" ? null : Number(text);
const bytes = (text) => text === "" ? null : Math.round(Number(text) * MEGA);
const simple = (at, was, now, keys, read = (x) => x || null) => keys.flatMap((k) => set(`${at}.${k}`, read(was[k]), read(now[k])));
const sources = {
  read: (data) => data.sources.map(sourceRow),
  changes: (data, first, rows) => rowChanges("sources", first, rows, (at, was, now) => [
    ...simple(at, was, now, ["root", "role", "owner", "language"]), ...(was.approval === now.approval ? [] : [{ at: `${at}.approval`, to: now.approval }]), ...LISTS.flatMap((k) => list(`${at}.${k}`, was[k], now[k])), ...byLanguage(`${at}.locales`, was.locales, now.locales),
    ...simple(at, was, now, NUMBERS, whole), ...set(`${at}.max_file_bytes`, bytes(was.size), bytes(now.size))],
  (x) => ({ id: x.id.trim(), kind: x.kind, ...(x.elsewhere ? { elsewhere: true } : { root: x.root.trim() }), role: x.role, ...(x.approval === "unstated" ? {} : { approval: x.approval }) })),
  missing: (app, rows) => rows.some((x) => !x.old && (!x.id.trim() || !x.elsewhere && !x.root.trim())) ? app.t("reports.set.sources.empty") : rows.length ? "" : app.t("reports.set.sources.one"),
  draw(app, data, rows, touched, draw, file) {
    const { el, button, code, muted, state } = app.parts;
    const its = (name) => app.t(`reports.set.${name}`);
    const first = (x) => x === rows[0] || !x.old; // An explanation that stands in every entry is not read.
    const where = (x) => x.kind === "live" ? el("p", {}, its("address"), " ", code(x.address)) : x.elsewhere ? el("p", {}, its("elsewhere"), " ", app.parts.link(its("tab.permissions"), () => app.go(place(app, "permissions")))) : x.kind === "feed" && !x.root ? muted(its("feed"))
      : [field(app, "root", line(app, x, "root", touched, { dir: "ltr" }), first(x)), x.old && file.folders?.[x.old] === false ? el("p", {}, state("warn", its("nofolder"))) : null];
    const fresh = (x) => x.old ? null : [field(app, "id", line(app, x, "id", touched, { dir: "ltr" })), app.parts.field(its("lies"), app.parts.select([["", its("lies.inside")], ["yes", its("lies.elsewhere")]], x.elsewhere ? "yes" : "", { on: { change: (e) => { x.elsewhere = Boolean(e.target.value); draw(true); } } }), its("lies.hint"))];
    const others = (x) => [...new Set([...data.languages, ...Object.keys(x.locales)])].filter((l) => l !== (x.language || data.languages[0]) || lines(x.locales[l]).length);
    const more = (x) => !x.old ? muted(its("sources.later")) : el("details", { class: "more", open: open.has(x.old), on: { toggle: (e) => { if (e.target.open) open.add(x.old); else open.delete(x.old); } } }, el("summary", {}, its("sources.more")), el("div", { class: "columns" },
      field(app, "include", several(app, x, "include", touched)), field(app, "exclude", several(app, x, "exclude", touched)),
      field(app, "language", choice(app, x, "language", touched, [["", app.t("reports.set.language.first", { name: tongue(app, data.languages[0]) })], ...languages(app, data, x.language ? [x.language] : [])])),
      others(x).map((l) => app.parts.field(app.t("reports.set.locales", { name: tongue(app, l) }), several(app, x.locales, l, touched), its("locales.hint"))),
      field(app, "owner", line(app, x, "owner", touched)), field(app, "readers", several(app, x, "readers", touched, { dir: "auto" })), field(app, "size", number(app, x, "size", touched, { step: "any", placeholder: "20" })),
      x.kind === "live" ? field(app, "max_pages", number(app, x, "max_pages", touched, { min: "1", placeholder: "1000" })) : null, x.kind === "live" || x.kind === "feed" || x.elsewhere ? field(app, "max_age_days", number(app, x, "max_age_days", touched, { min: "1", placeholder: "7" })) : null));
    return [el("p", {}, its("sources.why")), rows.map((x) => rowBox(app, rows, x, x.id ? app.parts.source(x.id) : its("sources.new"), draw, fresh(x), where(x),
      el("div", { class: "columns" }, field(app, "role", choice(app, x, "role", touched, ROLES.map((r) => [r, app.t(`reports.role.${r}`)])), first(x)), field(app, "approval", choice(app, x, "approval", touched, ["unstated", "approved", "draft"].map((a) => [a, app.t(`reports.approval.${a}`)])), first(x))), more(x))),
      button(its("sources.add"), () => { rows.push({ old: "", id: "", kind: "files", elsewhere: false, root: "", role: "publication", approval: "unstated", locales: {} }); draw(true, "fieldset.entry:last-of-type input"); })];
  },
};
const open = new Set(); // details that a person opened

const ruleRow = (x) => ({ old: x.id, id: x.id, question: x.question, within: x.within, authority: [...x.authority], targets: [...x.targets], require_approval: x.require_approval });
const rules = {
  read: (data) => (data.rules ?? []).map(ruleRow),
  changes: (data, first, rows) => rowChanges("rules", first, rows, (at, was, now) => ["question", "within", "authority", "targets", "require_approval"].flatMap((k) => same(was[k], now[k]) ? [] : [{ at: `${at}.${k}`, to: now[k] }]),
    (x) => ({ question: x.question, within: x.within, authority: x.authority, targets: x.targets, require_approval: x.require_approval })),
  missing: (app, rows) => rows.some((x) => !x.authority.length || !x.targets.length || !x.within.trim()) ? app.t("reports.set.rules.empty") : "",
  draw(app, data, rows, touched, draw) {
    const { el, button } = app.parts;
    const its = (name) => app.t(`reports.set.${name}`), ids = data.sources.map((x) => x.id);
    return [el("p", {}, its("rules.why")), rows.length ? null : el("p", {}, its("rules.none")), rows.map((x) => rowBox(app, rows, x, x.id || its("rules.new"), draw,
      el("div", { class: "columns" }, ticks(app, its("authority"), its("authority.hint"), [...new Set([...ids, ...x.authority])], x.authority, touched), ticks(app, its("targets"), its("targets.hint"), [...new Set([...ids, ...x.targets])], x.targets, touched),
        field(app, "question", choice(app, x, "question", touched, ROLES.map((r) => [r, app.t(`reports.question.${r}`)]))), field(app, "within", line(app, x, "within", touched, { dir: "ltr" }))),
      el("label", { class: "tick" }, el("input", { type: "checkbox", checked: x.require_approval, on: { change: (e) => { x.require_approval = e.target.checked; touched(); } } }), " ", its("require_approval")))),
      button(its("rules.add"), () => { rows.push({ old: "", id: "", question: "obligation", within: "all", authority: [], targets: [], require_approval: true }); draw(true, "fieldset.entry:last-of-type input"); })];
  },
};

const text = (value) => value === undefined ? "" : String(value);
const limits = {
  read: (data) => ({ languages: data.languages.join("\n"), as_of: data.as_of.slice(0, 19), age: text(data.figures?.max_age_days), questions: text(data.gate?.questions), tables: text(data.gate?.tables), ...Object.fromEntries(SEVERITIES.map((x) => [x, text(data.gate?.new?.[x])])) }),
  changes(data, was, now) {
    const gate = data.gate ?? {}, left = (k) => now[k] !== "", some = SEVERITIES.some(left);
    const none = !some && !left("questions") && !left("tables");
    const changed = [...SEVERITIES, "questions", "tables"].some((k) => was[k] !== now[k]);
    return [...list("languages", was.languages, now.languages), ...(was.as_of === now.as_of ? [] : [{ at: "as_of", to: `${now.as_of.length === 16 ? `${now.as_of}:00` : now.as_of}Z` }]),
      ...(was.age === now.age ? [] : now.age === "" ? [{ at: "figures.max_age_days", remove: true }] : [{ at: "figures.max_age_days", to: Number(now.age) }]),
      ...(!changed ? [] : none && data.gate ? [{ at: "gate", remove: true }] : [...(gate.new && !some ? [{ at: "gate.new", remove: true }] : simple("gate.new", was, now, SEVERITIES, whole)), ...simple("gate", was, now, ["questions", "tables"], whole)])];
  },
  // The program adds the signs that documents in the other languages need, also those in the language that was the main one.
  whole: async (app, edits, now) => {
    if (!edits.some((x) => x.at === "languages")) return edits;
    const [main, ...others] = lines(now.languages);
    try { return [...(await app.ask("settings.languages", { project: app.project, main, languages: [main, ...others] })).result.edits, ...edits.filter((x) => x.at !== "languages")]; } catch { return edits; }
  },
  missing: (app, now) => !lines(now.languages).length ? app.t("reports.set.languages.empty") : now.as_of ? "" : app.t("reports.set.as_of.empty"),
  draw(app, data, now, touched, draw) {
    const { el, button, head, muted, row } = app.parts;
    const its = (name) => app.t(`reports.set.${name}`);
    const present = button(its("as_of.now"), () => { now.as_of = new Date().toISOString().slice(0, 19); draw(true); });
    return [head(its("languages.title")), field(app, "languages", several(app, now, "languages", touched)), muted(`${its("languages.are")} ${listed(app, lines(now.languages).map((x) => tongue(app, x)))}`), muted(its("languages.names")),
      head(its("as_of.title")), field(app, "as_of", app.parts.input(now.as_of, { type: "datetime-local", step: "1", dir: "ltr", on: typed(now, "as_of", touched) })), row(present),
      head(its("age.title")), field(app, "age", number(app, now, "age", touched, { min: "1" })),
      head(its("gate.title")), el("p", {}, its("gate.why")), data.gate?.enabled === false ? muted(its("gate.off")) : null,
      el("div", { class: "columns" }, SEVERITIES.map((x) => app.parts.field(app.t(`reports.severity.${x}`), number(app, now, x, touched))), ["questions", "tables"].map((x) => field(app, x, number(app, now, x, touched))))];
  },
};
const FORMS = { pairs, words, sources, rules, limits };

// The page ----------------------------------------------------------------------------------

function tabs(app, part) {
  const { el } = app.parts;
  return el("div", { class: "tabs k-tabs", role: "navigation", "aria-label": app.t("reports.set.parts") }, ["", ...TABS].map((x) => { const draft = drafts.get(`${app.project}/${x}`);
    return el("a", { href: `#${place(app, x)}`, "aria-current": x === part ? "page" : undefined }, app.t(`reports.set.tab.${x || "overview"}`), draft && !same(draft.first, draft.values) ? el("span", { class: "unsaved" }, " ", app.t("reports.set.unsaved")) : null); }));
}

function told(app, part) { // what the last saving did, until another part is opened
  const { el, primary, state } = app.parts, last = saved.get(app.project);
  if (!last || last.part !== part) { saved.delete(app.project); return null; }
  return el("section", { class: "card done", tabindex: "-1" }, el("p", {}, state("ok", app.t(last.kept ? "reports.set.saved" : "reports.set.same"))), last.kept ? el("p", {}, app.t("reports.set.keptin"), " ", el("code", { dir: "ltr" }, last.kept)) : null,
    last.effects.length ? [el("h2", {}, app.t("reports.set.next")), el("ul", {}, last.effects.map((x) => el("li", {}, app.t(`reports.effect.${x}`))))] : last.kept ? el("p", {}, app.t("reports.set.nochange")) : null,
    last.kept && last.effects.length ? el("div", { class: "row" }, primary(app.t("reports.tocheck"), () => app.check())) : null);
}

// Writes a change if the file is still the one that this page shows. Otherwise the page is shown again, and what was typed stays.
async function save(app, part, file, given, refused, action = "settings.save") {
  try {
    const { outcome } = await app.start(action, { project: app.project, was: file.digest, ...given }, { title: app.t("reports.set.saving") });
    drafts.delete(`${app.project}/${part}`);
    if (outcome.result.written) { own.set(outcome.result.was, outcome.result.digest); own.delete(outcome.result.digest); } // The newest leads nowhere, also after a way back.
    saved.set(app.project, { part, ...outcome.result });
    app.go(place(app, part));
  } catch (problem) {
    if (elsewhere(problem)) throw problem;
    const now = await app.ask("settings.look", { project: app.project });
    if (now.digest !== file.digest) return app.go(place(app, part));
    refused(problem.message);
  }
}

function conflict(app, draft, file, mine) {
  const { el, button, primary, state } = app.parts;
  return el("section", { class: "card changed" }, el("p", {}, state("warn", app.t("reports.set.changed"))), el("p", {}, app.t(mine ? "reports.set.changed.both" : "reports.set.changed.text")),
    el("div", { class: "row" }, primary(app.t(mine ? "reports.set.changed.join" : "reports.set.changed.mine"), () => { if (mine) mine(); draft.digest = file.digest; app.go(location.hash.slice(1)); }), button(app.t("reports.set.changed.theirs"), () => { drafts.delete(draft.key); app.go(location.hash.slice(1)); })));
}

function kept(app, part, file, values) { // what was typed before, or what the file says
  const key = `${app.project}/${part}`, old = drafts.get(key);
  if (old && !same(old.first, old.values)) return old;
  const draft = { key, digest: file.digest, first: copy(values), values: copy(values) };
  drafts.set(key, draft);
  return draft;
}

function form(root, app, part, file) {
  const { el, button, primary } = app.parts, kind = FORMS[part], now = kind.read(file.data);
  const draft = kept(app, part, file, now), join = () => { draft.values = together(draft.first, draft.values, now); draft.first = copy(now); draft.digest = file.digest; }, box = el("div", { class: "refused", tabindex: "-1", role: "alert" });
  let last = draft.digest;
  while (own.has(last)) last = own.get(last);
  if (last === file.digest) join(); // Only another part of these settings was saved.
  if (draft.digest !== file.digest) root.append(conflict(app, draft, file, join));
  const refused = (message) => { box.replaceChildren(el("p", {}, app.parts.state("error", app.t("reports.set.refused"))), program(app, message)); box.focus(); };
  const inside = el("div", { class: "form" }), note = el("p", { class: "muted", role: "status" });
  const keep = primary(app.t("reports.set.save"), app.attempt(async () => {
    box.replaceChildren();
    const missing = kind.missing(app, draft.values);
    if (missing) { box.replaceChildren(app.parts.state("error", missing)); box.focus(); return; }
    const edits = kind.changes(file.data, draft.first, draft.values);
    if (edits.length) await save(app, part, file, { edits: JSON.stringify(kind.whole ? await kind.whole(app, edits, draft.values) : edits) }, refused); else touched();
  }));
  const undo = button(app.t("reports.set.undo"), () => { drafts.delete(draft.key); app.go(location.hash.slice(1)); });
  const touched = () => { const changed = !same(draft.first, draft.values); keep.hidden = draft.digest !== file.digest; undo.hidden = !changed; note.textContent = app.t(changed ? "reports.set.open" : "reports.set.asfile"); };
  const act = (given) => save(app, part, file, given ?? {}, refused, given ? "settings.save" : "settings.apart"); // an answer to what the program found, apart from what was typed
  const draw = (changed, focus) => { inside.replaceChildren(...kind.draw(app, file.data, draft.values, touched, draw, file, act).flat(Infinity).filter(Boolean)); if (changed) touched(); if (focus) [...inside.querySelectorAll(focus.split(" ")[0])].pop()?.querySelector(focus.split(" ")[1])?.focus(); };
  draw(); touched();
  root.append(inside, box, el("div", { class: "foot bar-foot" }, note, undo, keep));
}

function editor(root, app, file) {
  const { el, button, head, link, muted, primary, state } = app.parts;
  const plain = file.text === null ? "" : file.text.replace(/\r\n?/g, "\n"), draft = kept(app, "text", file, { text: plain });
  if (draft.digest !== file.digest) root.append(conflict(app, draft, file));
  const area = el("textarea", { class: "source", rows: "26", dir: "ltr", spellcheck: "false", autocapitalize: "off", autocomplete: "off", wrap: "off", id: "project-text", "aria-describedby": "project-text-hint" });
  area.value = draft.values.text;
  const box = el("div", { class: "refused", tabindex: "-1", role: "alert" }), note = el("p", { class: "muted", role: "status" });
  const refused = (message) => {
    const at = message.includes("(at end of document)") ? area.value.split("\n").length : Number(message.match(/\(at line (\d+)/)?.[1] ?? 0);
    const jump = () => { const rows = area.value.split("\n"), start = rows.slice(0, at - 1).join("\n").length + (at > 1 ? 1 : 0); area.focus(); area.setSelectionRange(start, start + (rows[at - 1] ?? "").length); area.scrollTop = area.scrollHeight * (at - 5) / rows.length; };
    box.replaceChildren(el("p", {}, state("error", app.t("reports.set.refused"))), program(app, message), at ? link(app.t("reports.set.toline", { n: app.number(at) }), jump) : "");
    box.focus();
  };
  const given = () => ({ project: app.project, was: file.digest, text: area.value });
  const check = button(app.t("reports.set.check"), app.attempt(async () => {
    try { const found = (await app.ask("settings.try", given())).result;
      box.replaceChildren(el("p", {}, state("ok", app.t("reports.set.readable"))), found.effects.length ? el("ul", {}, found.effects.map((x) => el("li", {}, app.t(`reports.effect.${x}`)))) : el("p", {}, app.t("reports.set.nochange"))); box.focus(); }
    catch (problem) { const now = await app.ask("settings.look", { project: app.project }); if (now.digest !== file.digest) app.go(place(app, "text")); else refused(problem.message); }
  }));
  const keep = primary(app.t("reports.set.save"), app.attempt(async () => { box.replaceChildren(); await save(app, "text", file, { text: area.value }, refused); }));
  const undo = button(app.t("reports.set.undo"), () => { drafts.delete(draft.key); app.go(place(app, "text")); });
  const touched = () => { draft.values.text = area.value; const changed = !same(draft.first, draft.values); keep.hidden = check.hidden = draft.digest !== file.digest; undo.hidden = !changed; note.textContent = app.t(changed ? "reports.set.open" : "reports.set.asfile"); };
  area.addEventListener("input", touched);
  touched();
  root.append(el("p", {}, app.t("reports.set.text.why")), file.text === null ? el("p", {}, state("error", app.t("reports.set.nottext"))) : "", el("label", { class: "bold", for: "project-text" }, file.file), area, el("p", { class: "muted", id: "project-text-hint" }, app.t("reports.set.text.hint")),
    box, el("div", { class: "foot bar-foot" }, note, undo, check, keep), head(app.t("reports.set.earlier")), muted(app.t("reports.set.earlier.where", { folder: file.folder })));
  if (!file.earlier.length) { root.append(el("p", {}, app.t("reports.set.earlier.none"))); return; }
  const looked = el("div", { class: "looked" });
  const look = (x) => app.attempt(async () => { const old = await app.ask("settings.earlier", { project: app.project, name: x.name });
    if (old.text === null) { looked.replaceChildren(state("error", app.t("reports.set.nottext"))); return; }
    const back = button(app.t("reports.set.earlier.take"), () => { area.value = old.text; touched(); area.focus(); area.scrollIntoView({ block: "center" }); });
    looked.replaceChildren(el("h3", { tabindex: "-1" }, app.t("reports.set.earlier.of", { time: minute(x.at) })), old.problem ? el("p", {}, state("warn", app.t("reports.set.earlier.damaged"))) : "", el("pre", { class: "preview-text", dir: "ltr", tabindex: "0" }, old.text), el("div", { class: "row" }, back, muted(app.t("reports.set.earlier.then")))); looked.firstChild.focus(); });
  root.append(el("ul", { class: "versions" }, file.earlier.map((x) => el("li", {}, el("bdi", { dir: "ltr" }, minute(x.at)), " ", link(app.t("reports.set.earlier.look"), look(x), { "aria-label": `${app.t("reports.set.earlier.look")}: ${minute(x.at)}` })))), looked);
}

const KINDS = ["folders", "network", "programs", "pictures", "examples", "models", "sharing"];
function permissions(root, app, file) {
  const { el, button, code, head, input, muted, state } = app.parts;
  const may = (name, values) => app.t(`reports.may.${name}`, values), allowed = file.allowed ?? {};
  root.append(el("p", {}, may("why")), el("p", {}, may(file.permission ? "file" : "nofile"), " ", code(file.permission || file.place)));
  if (file.refused) root.append(el("section", { class: "card" }, el("p", {}, state("error", may("refused"))), program(app, file.refused)));
  const covers = (kind, rule, asked) => !rule.ended && (kind === "examples" ? rule.examples.includes(asked) : rule.sources.includes(asked));
  const one = (kind) => {
    const asked = (file.asks?.[kind] ?? []).map((x) => x.source ?? x), rules = allowed[kind] ?? [], lacking = asked.filter((x) => !rules.some((r) => covers(kind, r, x)));
    const tone = lacking.length ? ["warn", may("lacking", { names: listed(app, lacking.map(app.parts.source)) })] : rules.some((r) => !r.ended) ? ["ok", may(asked.length || ["models", "sharing"].includes(kind) ? "allowed" : "unused")] : ["off", may(["models", "sharing"].includes(kind) ? "off" : "not")];
    const about = (r) => el("li", {}, el("bdi", {}, r.name), r.places.filter(Boolean).map((x) => [" ", code(x)]), " ", r.ended ? state("warn", may("ended", { date: day(r.until) })) : el("span", { class: "muted" }, r.until ? may("until", { date: day(r.until) }) : may("always")), r.private ? el("div", {}, state("warn", may("private"))) : null, r.ignore_robots ? el("div", {}, state("warn", may("robots"))) : null);
    const name = (x) => {
      const box = input("", { dir: "ltr" }), why = el("div", { role: "alert", tabindex: "-1" });
      const go = button(may("folder.allow"), app.attempt(async () => {
        why.replaceChildren();
        if (!box.value.trim()) { why.replaceChildren(el("p", {}, state("error", app.t("app.needed", { name: may("folder", { name: app.parts.source(x) }) })))); box.focus(); return; }
        try { await app.start("folders.permit", { project: app.project, folders: [{ source: x, path: box.value.trim() }] }, { title: may("folder.saving") }); }
        catch (problem) { if (elsewhere(problem)) throw problem; why.replaceChildren(el("p", {}, state("error", may("folder.failed"))), program(app, problem.message)); why.focus(); return; }
        app.say(may("folder.done"));
        app.go(place(app, "permissions"));
      }));
      const choose = app.pick ? button(may("folder.pick"), app.attempt(async () => { const found = await app.pick({ show: "folders", title: may("folder", { name: app.parts.source(x) }), path: box.value.trim() }); if (found) box.value = found; box.focus(); })) : null;
      return [el("div", { class: "row name-folder" }, app.parts.field(may("folder", { name: app.parts.source(x) }), box, may("folder.hint")), choose, go), why];
    };
    return el("section", { class: "card" }, head(may(kind)), el("p", {}, state(...tone)), muted(may(`${kind}.about`)), rules.length ? el("ul", {}, rules.map(about)) : null, kind === "folders" ? lacking.map(name).flat() : null);
  };
  root.append(el("section", { class: "card" }, head(may("own")), el("p", {}, state("ok", may("own.always"))), muted(may("own.about"))), KINDS.map(one).reduce((all, x) => { all.append(x); return all; }, document.createDocumentFragment()), muted(may("byhand")));
}

// Documents that were read in the wrong language, each with the way to set it right.
async function reading(root, app, file) {
  const { el, button, card, empty, muted, paged, primary, state, tag } = app.parts, says = (name, values) => app.t(`reports.set.read.${name}`, values), named = (x) => tongue(app, x);
  const found = (await app.ask("settings.languages", { project: app.project })).result, rows = found.misread, main = found.languages[0];
  const box = el("div", { class: "refused", tabindex: "-1", role: "alert" }), refused = (message) => { box.replaceChildren(el("p", {}, state("error", app.t("reports.set.refused"))), program(app, message)); box.focus(); };
  const act = (given) => app.attempt(() => save(app, "languages", file, given, refused, "settings.read"));
  const others = (read) => [...new Set([...found.languages, "en", "ar"])].filter((x) => x !== read), said = (all, language) => all.map(({ source, path }) => ({ source, path, language }));
  const one = (x) => el("div", {}, el("bdi", { dir: "ltr" }, app.parts.placed(`${x.source}/${x.path}`)), el("div", { class: "row" }, el("span", { class: "muted" }, says("in", { language: named(x.read) })),
    x.next !== x.read ? tag(says("next", { language: named(x.next) }), "good") : others(x.read).map((y) => button(says("as", { language: named(y) }), act({ read: said([x], y) }), { class: "small", "aria-label": `${says("as", { language: named(y) })}: ${x.path}` }))));
  const left = rows.filter((x) => x.next === x.read), groups = [...new Set(left.map((x) => `${x.source} ${x.read}`))].map((key) => left.filter((x) => `${x.source} ${x.read}` === key)).filter((all) => all.length > 1);
  root.append(el("p", {}, says("why")), box, ...[
    found.first ? card(el("p", {}, state("warn", says("better", { first: named(found.first), more: app.number(found.orders[found.first]), main: named(main), count: app.number(found.orders[main]) }))), el("div", { class: "row" }, primary(says("take", { language: named(found.first) }), act({ main: found.first })))) : null,
    rows.length ? el("h2", {}, says("found", { count: app.number(found.total) })) : empty(says("none"), says("none.about"), button(app.t("reports.set.tab.sources"), () => app.go(place(app, "sources")))),
    ...groups.map((all) => el("div", { class: "row" }, muted(says("all.about", { source: app.parts.source(all[0].source), count: app.number(all.length) })), others(all[0].read).map((y) => button(says("all", { language: named(y) }), act({ read: said(all, y) }))))),
    rows.length ? paged({ rows, draw: one, size: 25, label: app.t("reports.set.tab.languages") }) : null].filter(Boolean));
}

function overview(root, app, file) {
  const { el, code, muted } = app.parts, data = file.data;
  const count = { pairs: data.translations?.length ?? 0, words: data.terms?.length ?? 0, sources: data.sources.length, rules: data.rules?.length ?? 0 };
  root.append(el("p", {}, app.t("reports.set.about")), el("p", { class: "muted" }, app.t("reports.set.file"), " ", code(file.path)),
    el("div", { class: "cards" }, TABS.map((x) => el("a", { class: "card part", href: `#${place(app, x)}` }, el("strong", {}, app.t(`reports.set.tab.${x}`)), el("span", { class: "muted" }, app.t(`reports.set.for.${x}`)), x in count ? el("span", {}, app.t("reports.set.count", { n: app.number(count[x]) })) : null))),
    setting(app, data.judge?.enabled !== false, () => app.go(place(app))),
    muted(app.t("reports.set.safe")));
}

async function show(root, app, rest = "") {
  const { el, muted, state, title } = app.parts, part = TABS.includes(rest) ? rest : "";
  const file = await app.ask("settings.look", { project: app.project });
  root.classList.add("reports");
  root.append(title(app.t("reports.set.title")), tabs(app, part), ...[told(app, part)].filter(Boolean));
  if (file.problem && part !== "text") {
    root.append(el("section", { class: "card" }, el("p", {}, state("error", app.t("reports.set.damaged"))), program(app, file.problem), muted(app.t("reports.set.damaged.next")), el("div", { class: "row" }, app.parts.primary(app.t("reports.set.damaged.go"), () => app.go(place(app, "text"))))));
    return;
  }
  if (file.problem) root.append(el("section", { class: "card" }, el("p", {}, state("error", app.t("reports.set.damaged"))), program(app, file.problem)));
  if (part === "") overview(root, app, file); else if (part === "text") editor(root, app, file); else if (part === "permissions") permissions(root, app, file); else if (part === "languages") await reading(root, app, file); else form(root, app, part, file);
}

export const pages = [{ path: "/project/:project/settings", title: "reports.set.title", project: true, show }];
