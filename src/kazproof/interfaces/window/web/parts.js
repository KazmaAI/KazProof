// Building blocks. Text only ever becomes text: there is no way to hand over markup.
import { ICONS } from "./icons.js";

// The frame puts its texts and its number format here. Blocks with words of their own take them from it.
export const words = { t: (name) => name, number: String, tell: () => {} };
const t = (name, values) => words.t(name, values);
let count = 0;
const fresh = (name) => `${name}-${++count}`;

// A browser breaks 2026-12-24 behind a sign. A text with a date stays one piece of its line, and the date one piece of the text.
const DAY = /(\d{4}-\d\d-\d\d(?: \d\d:\d\d)?)/, BARE = ["button", "option", "textarea", "title"];
const whole = (value) => el("span", {}, ...value.split(DAY).map((x, n) => (n % 2 ? Object.assign(document.createElement("span"), { className: "k-whole", textContent: x }) : document.createTextNode(x))));

export function el(tag, given = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(given)) {
    if (value === undefined || value === null || value === false) continue;
    if (key === "on") for (const [event, act] of Object.entries(value)) node.addEventListener(event, act);
    else if (key === "class") node.className = value;
    else if (key === "data") Object.assign(node.dataset, value);
    else if (["innerHTML", "outerHTML", "srcdoc"].includes(key) || key.startsWith("on")) throw new Error(`${key} is not allowed`);
    else if (key in node && !["list", "form", "role"].includes(key) && typeof value !== "string") node[key] = value;
    else node.setAttribute(key, value === true ? "" : value);
  }
  node.append(...children.flat(Infinity).filter((x) => x !== undefined && x !== null && x !== false).map((x) => (typeof x === "string" && DAY.test(x) && !BARE.includes(tag) ? whole(x) : x)));
  return node;
}
// What the program says beside its answers: words for places in documents, and for its own fixed sentences. See plain.py.
const learnt = { places: new Map(), said: new Map() };
export function learn(told) { for (const [kind, all] of Object.entries(learnt)) { if (all.size > 5000) all.clear(); for (const [name, value] of Object.entries(told?.[kind] ?? {})) all.set(name, value); } }
const arabic = () => document.documentElement.lang === "ar";
// A sentence of the program in the language of the window, as far as it has words there.
export const sentence = (value) => { const known = learnt.said.get(value), said = (arabic() && known?.[1]) || known?.[0]; return said ? renamed(said) : value; };
// People know a source by its folder, and the program by an ID that it made. `sources` tells the window how each one of the open project is called. An address and a request keep the ID.
let called = new Map();
export function sources(names) { called = new Map(Object.entries(names ?? {}).filter(([id, name]) => id !== name)); }
export const source = (id) => called.get(id) ?? id;
// A place such as `governing/price-list.md:12`, with the folder in front.
export const placed = (value) => { const at = value.indexOf("/"), name = at > 0 && called.get(value.slice(0, at)); return name ? name + value.slice(at) : value; };
// The same in a sentence of the program. What stands in a quotation belongs to a document and stays.
export const renamed = (value) => (called.size ? value.split(/(“[^”]*”|«[^»]*»)/).map((x, n) => (n % 2 ? x : x.replace(/(^|[\s\u2066\u2068])([A-Za-z0-9][\w.-]*)(?=\/)/g, (all, before, id) => (called.has(id) ? before + called.get(id) : all)))).join("") : value);
// The direction of what is shown. A browser takes the first letter, also of a name or path that a sentence keeps apart, and an Arabic sentence that begins with one would run from the left.
export const sense = (shown) => { const bare = String(shown ?? "").replace(/[\u2066-\u2068][^\u2069]*\u2069/g, ""); return bare !== shown && /[\u0600-\u06ff]/.test(bare) ? "rtl" : "auto"; };
// The same with the English words below, for whoever has to help.
export const program = (value, given = {}) => { const known = learnt.said.get(value); return el("div", { class: "k-program" }, arabic() && known?.[1] ? el("p", {}, known[1]) : null, el("p", { class: "muted", lang: "en", dir: "ltr", ...given }, known?.[0] ?? value)); };
// A refusal in place of a part of the page, in the language of the window. In Arabic the English words stand below.
export const refusal = (value) => { const said = sentence(value); return el("div", {}, state("error", said), arabic() && said !== value ? el("p", { class: "muted", lang: "en", dir: "ltr" }, learnt.said.get(value)?.[0] ?? value) : null); };
// Where something stands: the document and "page 3" or "paragraph 6". The exact place is its title. `line` is a line that the page knows by itself.
export const known = (value) => learnt.places.has(value);
export function spot(value, given = {}, line = null, own = true) { // `own` is false for a place that an earlier audit wrote down in its own names
  const [file, ...said] = learnt.places.get(value) ?? [value], where = said[Number(arabic())], comma = arabic() ? "، " : ", ";
  const plain = (x) => x.replace(/[\u0000-\u001f\u007f-\u009f\u200e\u200f\u061c\u2028-\u202e]/g, "\ufffd"); // A name with a hidden sign must not turn the rest around.
  return el("span", { ...given, title: where ? value : undefined }, file ? el("bdi", { dir: "ltr" }, plain(own ? placed(file) : file)) : null, where ? [file ? comma : "", el("bdi", {}, plain(where))] : null, line ? [comma, line] : null);
}
export const text = (value, given = {}) => el("p", given, value);
export const title = (value) => el("h1", {}, value);
export const head = (value) => el("h2", {}, value);
export const muted = (value) => el("p", { class: "muted" }, value);
// Only for screen readers.
export const unseen = (value, given = {}) => el("span", { ...given, class: "unseen" }, value);
// Words of a document. They keep their own direction and stand apart from what KazProof says.
export const quote = (value, given = {}) => el("blockquote", { dir: "auto", ...given }, value);
export const code = (value) => el("code", { dir: "ltr" }, value);
// Signs that nobody sees can make a passage look like another one. They become readable, in the same way as in a report.
export const visible = (value) => value.replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069\ufeff\ufffe\uffff]/g, (x) => `[U+${x.codePointAt(0).toString(16).toUpperCase().padStart(4, "0")}]`);
// A drawing beside words. `turns` is for arrows that follow the direction of the text.
export function icon(name, { turns = false } = {}) {
  const space = "http:" + "//www.w3.org/2000/svg", node = document.createElementNS(space, "svg"), path = document.createElementNS(space, "path");
  node.setAttribute("viewBox", "0 0 24 24");
  node.setAttribute("aria-hidden", "true");
  node.setAttribute("class", turns ? "icon turns" : "icon");
  path.setAttribute("d", ICONS[name] ?? ICONS.place);
  node.append(path);
  return node;
}

// Buttons and links -----------------------------------------------------------------------------
export const button = (label, act, given = {}) => el("button", { type: "button", ...given, on: { click: act } }, label);
export const primary = (label, act, given = {}) => button(label, act, { class: "primary", ...given });
export const link = (label, act, given = {}) => button(label, act, { class: "link", ...given });
// A real link to a page of the window, which can also be opened in a second tab.
export const to = (label, path, given = {}) => el("a", { class: "link", href: `#${path}`, ...given }, label);
// Whether nothing has the focus. A button that cannot be used any more loses it, and then somebody without a mouse would begin at the top.
export const lost = () => document.activeElement === document.body || Boolean(document.activeElement?.disabled);
// The way back to the list, above the title of a page.
export const back = (label, path) => el("div", { class: "k-back" }, to([icon("back", { turns: true }), label], path));
// The parts of one page: tabs("Parts of the settings", [["Rules", "/…/rules", true], …]). The last value marks the open one.
export const tabs = (label, places) => el("nav", { class: "k-tabs", "aria-label": label }, places.map(([name, path, here]) => el("a", { href: `#${path}`, "aria-current": here ? "page" : undefined }, name)));
export const row = (...children) => el("div", { class: "row" }, ...children);
export const card = (...children) => el("section", { class: "card" }, ...children);
export const tag = (label, kind) => el("span", { class: "tag", data: { kind } }, label);
// A state has a sign and a word, so that color is never the only difference.
const SIGNS = { ok: "✓", warn: "!", error: "✕", off: "○", busy: "…" };
export const state = (tone, label) => el("span", { class: "state", data: { tone } }, el("span", { "aria-hidden": "true" }, SIGNS[tone]), " ", label);
// The end of a page: one primary button, and what is less important beside it. The primary one is given first.
export const foot = (main, ...others) => el("div", { class: "foot sticks" }, ...others.reverse(), main);

// Fields ----------------------------------------------------------------------------------------
export function field(label, input, hint) {
  input.id ||= fresh("field");
  const told = hint ? el("p", { class: "muted", id: `${input.id}-hint` }, hint) : null;
  if (told) input.setAttribute("aria-describedby", told.id);
  return el("div", { class: "field" }, el("label", { for: input.id }, label), input, told);
}
export const input = (value = "", given = {}) => { const node = el("input", { type: "text", ...given }); node.value = value; return node; };
export const area = (value = "", given = {}) => { const node = el("textarea", { rows: 4, dir: "auto", ...given }); node.value = value; return node; };
export function select(choices, value, given = {}) {
  const node = el("select", given, choices.map(([key, label]) => el("option", { value: key }, label)));
  node.value = value;
  return node;
}
// One box to tick, with its words beside it. `.querySelector("input").checked` is its value.
export const check = (label, on, change, hint) => el("label", { class: "tick" }, el("input", { type: "checkbox", checked: Boolean(on), on: { change: (e) => change?.(e.target.checked) } }), el("span", {}, label, hint ? el("span", { class: "muted" }, " ", hint) : null));
// One of several, all of them visible. A choice is [value, label, explanation].
export function choose(label, choices, value, change) {
  const name = fresh("choice");
  return el("fieldset", { class: "choose" }, el("legend", {}, label), choices.map(([key, words_, hint]) =>
    el("label", { class: "tick" }, el("input", { type: "radio", name, value: key, checked: key === value, on: { change: () => change(key) } }), el("span", {}, words_, hint ? el("span", { class: "muted below" }, hint) : null))));
}

// What is shown -----------------------------------------------------------------------------------
export function table(heads, rows) {
  return el("div", { class: "scroll" }, el("table", {}, el("thead", {}, el("tr", {}, heads.map((h) => el("th", { scope: "col" }, h)))), el("tbody", {}, rows.map((r) => el("tr", {}, r.map((c) => el("td", {}, c)))))));
}
// Names and values: facts([["Read", "12 pages"], …]).
export const facts = (pairs) => el("dl", { class: "facts" }, pairs.filter(Boolean).map(([name, value]) => el("div", {}, el("dt", {}, name), el("dd", {}, value))));
// More for those who want it. A function is only asked when somebody opens it.
export function details(summary, ...children) {
  const node = el("details", { class: "more" }, el("summary", {}, summary));
  const fill = () => node.append(...children.flat(Infinity).map((x) => (typeof x === "function" ? x() : x)).flat(Infinity).filter(Boolean));
  if (children.some((x) => typeof x === "function")) node.addEventListener("toggle", fill, { once: true });
  else fill();
  return node;
}
// Why there is nothing here, and what makes sense next: empty("Nothing waits", "The last check …", primary(app.t("…"), act)).
export const empty = (titleText, why, ...next) => el("div", { class: "empty" }, icon("empty"), el("h2", {}, titleText), el("p", { class: "muted" }, why), next.length ? el("div", { class: "row" }, ...next) : null);
export const busy = (label) => el("p", { class: "muted busy", role: "status" }, el("span", { class: "bar", "aria-hidden": "true" }), label);
// Puts a text into the clipboard and says so.
export function copy(value, label = t("app.copy")) {
  const said = el("span", {}, label), sign = el("span", { class: "k-sign" }, icon("copy"));
  let back;
  const node = button([sign, said], async () => {
    let done = true;
    try { await navigator.clipboard.writeText(value); } catch { done = false; }
    said.textContent = done ? t("app.copied") : t("app.notcopied");
    sign.replaceChildren(icon(done ? "done" : "warning"));
    words.tell(said.textContent);
    clearTimeout(back);
    back = setTimeout(() => { said.textContent = label; sign.replaceChildren(icon("copy")); }, 2500);
  }, { class: "small" });
  return node;
}
// A line for the terminal, exactly as it has to be typed.
export const command = (value) => el("div", { class: "command" }, code(value), copy(value));

// Two texts ---------------------------------------------------------------------------------------
const pieces = (value) => value.match(/\s+|[\p{L}\p{M}\p{N}_]+|[^\s\p{L}\p{M}\p{N}_]/gu) ?? [];
// What stays, what is only in the first text and what is only in the second: [["same", …], ["gone", …], ["new", …]]. It only marks words and judges nothing.
export function differ(before, after) {
  const a = pieces(before), b = pieces(after), found = [];
  const add = (kind, value) => { if (!value) return; if (found.at(-1)?.[0] === kind) found.at(-1)[1] += value; else found.push([kind, value]); };
  let start = 0, enda = a.length, endb = b.length;
  while (start < enda && start < endb && a[start] === b[start]) start++;
  while (enda > start && endb > start && a[enda - 1] === b[endb - 1]) { enda--; endb--; }
  add("same", a.slice(0, start).join(""));
  const m = enda - start, n = endb - start;
  if (m * n > 4e6) { add("gone", a.slice(start, enda).join("")); add("new", b.slice(start, endb).join("")); }
  else {
    const wide = n + 1, most = new Uint32Array((m + 1) * wide), steps_ = [];
    for (let i = m - 1; i >= 0; i--) for (let j = n - 1; j >= 0; j--) most[i * wide + j] = a[start + i] === b[start + j] ? most[(i + 1) * wide + j + 1] + 1 : Math.max(most[(i + 1) * wide + j], most[i * wide + j + 1]);
    for (let i = 0, j = 0; i < m || j < n;) {
      if (i < m && j < n && a[start + i] === b[start + j]) { steps_.push(["same", a[start + i]]); i++; j++; }
      else if (j >= n || (i < m && most[(i + 1) * wide + j] >= most[i * wide + j + 1])) steps_.push(["gone", a[start + i++]]);
      else steps_.push(["new", b[start + j++]]);
    }
    // A gap between two changed words belongs to the change, or every word would stand alone.
    let group = [];
    const flush = () => {
      const side = (kind) => group.filter(([k]) => k === kind || k === "same").map(([, x]) => x).join("");
      if (side("gone").trim() && side("new").trim()) { add("gone", side("gone")); add("new", side("new")); }
      else for (const [kind, value] of group) add(kind, value);
      group = [];
    };
    steps_.forEach(([kind, value], at) => {
      if (kind !== "same" || (group.length && !value.trim() && (steps_[at + 1]?.[0] ?? "same") !== "same")) return group.push([kind, value]);
      flush();
      add("same", value);
    });
    flush();
  }
  add("same", a.slice(enda).join(""));
  return found;
}
// Pieces of `differ` as elements. The signs − and + come from the style, so they are not copied with the text. `which` is "both", "before" or "after".
export const marked = (found, which = "both") => found.filter(([kind]) => kind === "same" || which === "both" || (kind === "gone") === (which === "before")).map(([kind, value]) => {
  if (kind === "same") return value;
  const seen = value.trim(), from = value.length - value.trimStart().length, mark = (x) => el(kind === "gone" ? "del" : "ins", {}, x);
  return seen ? [value.slice(0, from), mark(seen), value.slice(from + seen.length)] : mark(value); // The gaps around a change stay without a mark.
});
export const signs = (before = t("app.onlyfirst"), after = t("app.onlysecond")) => el("p", { class: "muted signs" }, el("del", {}, before), " ", el("ins", {}, after));
// Two passages side by side, one below the other if there is no room. Each is { title, text, place, note }. `marks` shows what is only in one of them.
export function passages(first, second, { marks = true } = {}) {
  const found = marks && first.text && second.text ? differ(first.text, second.text) : null;
  const one = (x, which) => el("figure", {}, el("figcaption", {}, el("strong", {}, x.title), x.place ? el("span", { class: "muted", dir: "auto" }, x.place) : null), x.text ? quote(found ? marked(found, which) : x.text, x.lang ? { lang: x.lang } : {}) : el("p", { class: "muted" }, t("app.nopassage")), x.note ? el("p", { class: "muted" }, x.note) : null);
  return el("div", { class: "passages" }, one(first, "before"), one(second, "after"), found?.some(([kind]) => kind !== "same") ? signs() : null);
}

// Lists --------------------------------------------------------------------------------------------
// A long list in parts: paged({ rows, draw }) or paged({ load: async (from, size) => ({ rows, total }), draw }). `draw` returns an element, or the cells of a line if `heads` are given.
// `again()` of the element loads the same part once more, `again(0)` begins at the front.
export function paged({ rows, load, draw, heads, size = 25, label, none }) {
  const ask = load ?? (async (from, many) => ({ rows: rows.slice(from, from + many), total: rows.length }));
  const list = el("div"), told = el("p", { class: "muted" }), line = el("nav", { class: "pages", "aria-label": label ? `${label}: ${t("app.parts")}` : t("app.parts") });
  const node = el("div", { class: "paged" }, list, line);
  let at = 0, turn = 0;
  const earlier = button([icon("back", { turns: true }), t("app.earlier.part")], () => show(Math.max(0, at - size), true), { class: "small" });
  const later = button([t("app.next.part"), icon("next", { turns: true })], () => show(at + size, true), { class: "small" });
  line.append(earlier, told, later);
  async function show(from, moved = false) {
    const mine = ++turn;
    node.setAttribute("aria-busy", "true");
    try {
      let found = await ask(from, size);
      if (from && !found.rows.length) { from = Math.max(0, Math.ceil(found.total / size) - 1) * size; found = await ask(from, size); } // The list became shorter.
      if (mine !== turn) return;
      at = from;
      const { total } = found;
      list.replaceChildren(!found.rows.length ? (typeof none === "function" ? none() : none ?? muted(t("app.nothing"))) : heads ? table(heads, found.rows.map((x, n) => draw(x, from + n))) : el("ul", { class: "rows", "aria-label": label }, found.rows.map((x, n) => el("li", {}, draw(x, from + n)))));
      line.hidden = total <= size;
      told.textContent = t("app.part", { from: words.number(from + 1), to: words.number(from + found.rows.length), total: words.number(total) });
      earlier.disabled = !from;
      later.disabled = from + size >= total;
      if (moved) { words.tell(told.textContent); if (lost()) (later.disabled ? earlier : later).focus(); }
    } catch (problem) { if (mine === turn) list.replaceChildren(refusal(problem.message), row(button(t("app.again"), () => show(from)))); }
    finally { if (mine === turn) node.removeAttribute("aria-busy"); }
  }
  node.again = (from = at) => show(from);
  node.ready = show(0);
  return node;
}
// A line of filters. A filter is { name, label, choices: [[value, label], …] }, { name, label, search: true } or { name, label, tick: true }. `change` gets all values.
export function filters(all, change, values = {}) {
  const now = Object.fromEntries(all.map((x) => [x.name, values[x.name] ?? (x.tick ? false : "")]));
  const clear = link(t("app.allagain"), () => { for (const [n, x] of all.entries()) { now[x.name] = x.tick ? false : ""; if (x.tick) inputs[n].checked = false; else inputs[n].value = ""; } told(); inputs[0].focus(); });
  const told = () => { clear.hidden = !Object.values(now).some(Boolean); change({ ...now }); };
  let pause;
  const inputs = all.map((x) => {
    if (x.tick) return el("input", { type: "checkbox", checked: now[x.name], on: { change: (e) => { now[x.name] = e.target.checked; told(); } } });
    if (x.search) return input(now[x.name], { type: "search", dir: "auto", on: { input: (e) => { now[x.name] = e.target.value.trim(); clearTimeout(pause); pause = setTimeout(told, 250); } } });
    return select([["", x.all ?? t("app.every")], ...x.choices], now[x.name], { on: { change: (e) => { now[x.name] = e.target.value; told(); } } });
  });
  clear.hidden = !Object.values(now).some(Boolean);
  return el("div", { class: "filters", role: "search" }, all.map((x, n) => el("label", { class: x.tick ? "tick" : undefined }, x.tick ? [inputs[n], el("span", {}, x.label)] : [el("span", {}, x.label), inputs[n]])), clear);
}

// Questions ------------------------------------------------------------------------------------------
// A box above the page. The browser keeps the keys inside and gives the focus back at the end. `build(end)` returns what stands in it, and `end(answer)` closes it.
function box(titleText, build, otherwise) {
  return new Promise((done) => {
    const name = fresh("ask"), node = el("dialog", { "aria-labelledby": name });
    const end = (answer) => { window.removeEventListener("hashchange", leave); node.close(); node.remove(); done(answer); };
    const leave = () => end(otherwise);
    node.append(el("h2", { id: name }, titleText), ...build(end).flat(Infinity).filter(Boolean));
    node.addEventListener("cancel", (event) => { event.preventDefault(); leave(); });
    window.addEventListener("hashchange", leave);
    document.body.append(node);
    node.showModal();
    node.querySelector("[data-first]")?.focus();
  });
}
// A question that has to be answered before something happens. Resolves with true or false. `more` stands behind a fold, and `danger` marks what cannot be undone: then the focus is on No.
export const confirm = (titleText, bodies, yes, no, { danger = false, more } = {}) => box(titleText, (end) => [
  ...[bodies].flat().map((x) => (typeof x === "string" ? text(x) : x)), more ? details(t("app.details"), more) : null,
  el("div", { class: "foot" }, button(no, () => end(false), { data: danger ? { first: "" } : {} }), primary(yes, () => end(true), { class: danger ? "primary danger" : "primary", data: danger ? {} : { first: "" } })),
], false);
// A question with fields. A field is { name, label, hint, needed, value, area: true, choices }. Resolves with an object of texts, or null.
export const prompt = (titleText, bodies, fields, yes, no) => box(titleText, (end) => {
  const inputs = fields.map((x) => x.choices ? select(x.choices, x.value ?? x.choices[0]?.[0], { required: Boolean(x.needed) }) : x.area ? area(x.value, { required: Boolean(x.needed) }) : input(x.value, { required: Boolean(x.needed), dir: "auto" }));
  if (inputs[0]) inputs[0].dataset.first = "";
  const missing = el("p", { role: "alert" });
  const send = (event) => {
    event.preventDefault();
    const gap = fields.findIndex((x, n) => x.needed && !inputs[n].value.trim());
    if (gap < 0) return end(Object.fromEntries(fields.map((x, n) => [x.name, inputs[n].value.trim()])));
    missing.replaceChildren(state("error", t("app.needed", { name: fields[gap].label })));
    inputs[gap].setAttribute("aria-invalid", "true");
    inputs[gap].focus();
  };
  return [el("form", { novalidate: true, on: { submit: send } }, ...[bodies].flat().filter(Boolean).map((x) => (typeof x === "string" ? text(x) : x)), fields.map((x, n) => field(x.label, inputs[n], x.hint)), missing,
    el("div", { class: "foot" }, button(no, () => end(null)), el("button", { type: "submit", class: "primary" }, yes)))];
}, null);

// Something small that opens below a button and closes with Escape, with a click elsewhere, or when the focus leaves. `build(close)` returns what stands in it.
export function drop(label, build, given = {}) {
  const name = fresh("drop"), { end, ...rest } = given;
  const open = button([label, icon("more")], () => show(inside.hidden), { "aria-expanded": "false", "aria-controls": name, ...rest });
  const show = (yes, focus = yes) => {
    if (inside.contains(document.activeElement) && !yes) document.activeElement.blur(); // A field tells what was typed into it.
    if (yes === inside.hidden) inside.replaceChildren(...(yes ? el("div", {}, build(() => { show(false); open.focus(); })).childNodes : [])); // A closed list has no fields that somebody could find.
    inside.hidden = !yes;
    open.setAttribute("aria-expanded", String(yes));
    if (focus) inside.querySelector("a, button, input, select")?.focus();
  };
  const inside = el("div", { class: "panel", id: name, hidden: true });
  const node = el("div", { class: "drop", data: end ? { end: "" } : {} }, open, inside);
  node.show = show;
  node.addEventListener("keydown", (event) => {
    if (inside.hidden) return;
    if (event.key === "Escape") { event.stopPropagation(); show(false); open.focus(); }
    const step = { ArrowDown: 1, ArrowUp: -1 }[event.key], all = [...inside.querySelectorAll("a, button")];
    if (step && all.includes(event.target)) { event.preventDefault(); all.at((all.indexOf(event.target) + step) % all.length).focus(); }
  });
  node.addEventListener("focusout", (event) => { if (event.relatedTarget && !node.contains(event.relatedTarget)) show(false); });
  document.addEventListener("pointerdown", function away(event) { if (!node.isConnected) document.removeEventListener("pointerdown", away); else if (!node.contains(event.target)) show(false); });
  return node;
}

// Work in several steps -----------------------------------------------------------------------------
// steps(root, [{ title, show(body, data, all), check(data), primary }], { data, done(data), cancel }). `check` returns what is still missing as a sentence, or nothing. It may take time.
// The list of steps shows where the person is and goes back to every step that was reached. `done` runs with the last primary button.
export function steps(root, all, { data = {}, done, cancel, label = t("app.steps") } = {}) {
  let at = 0, reached = 0;
  const list = el("ol", { "aria-label": label }), body = el("div", { class: "k-step" }), missing = el("div", { role: "alert" });
  const back = button(t("app.back"), () => (at ? go(at - 1) : cancel?.())), next = primary("", forward);
  root.append(el("div", { class: "k-steps" }, el("aside", {}, el("h2", {}, label), list), el("div", { class: "k-side" }, body, missing, el("div", { class: "foot sticks" }, back, next))));
  async function forward() {
    missing.replaceChildren();
    next.disabled = back.disabled = true;
    try {
      const gap = await all[at].check?.(data);
      if (gap) return missing.replaceChildren(state("error", gap));
      if (at + 1 < all.length) await go(at + 1);
      else await done?.(data);
    } catch (problem) { console.warn(problem); missing.replaceChildren(refusal(problem.message)); }
    finally { next.disabled = false; back.disabled = !at && !cancel; if (lost()) next.focus(); }
  }
  async function go(to_, quiet = false) {
    at = to_;
    reached = Math.max(reached, at);
    missing.replaceChildren();
    list.replaceChildren(...all.map((x, n) => {
      const where = n === at ? t("app.step.now") : n < reached ? t("app.step.done") : t("app.step.open");
      return el("li", {}, el("button", { type: "button", disabled: n > reached, "aria-current": n === at ? "step" : undefined, on: { click: () => n !== at && go(n) } }, el("span", { class: "mark", "aria-hidden": "true" }, n === at ? "●" : n < reached ? "✓" : "○"), el("span", {}, `${words.number(n + 1)}. ${x.title}`), unseen(` (${where})`)));
    }));
    const heading = el("h1", { tabindex: "-1" }, all[at].title);
    const inside = el("div");
    body.replaceChildren(el("p", { class: "muted" }, t("app.step", { now: words.number(at + 1), all: words.number(all.length) })), heading, inside);
    next.textContent = all[at].primary ?? (at + 1 < all.length ? t("app.next") : t("app.finish"));
    back.hidden = !at && !cancel;
    back.disabled = false;
    back.textContent = at ? t("app.back") : t("app.cancel");
    if (!quiet) { heading.focus({ preventScroll: true }); window.scrollTo(0, 0); }
    try { await all[at].show(inside, data, me); }
    catch (problem) { console.warn(problem); inside.replaceChildren(refusal(problem.message), row(button(t("app.again"), () => go(at)))); }
  }
  const me = { data, go, next: forward, primary: next, get at() { return at; } };
  me.ready = go(0, true);
  return me;
}
