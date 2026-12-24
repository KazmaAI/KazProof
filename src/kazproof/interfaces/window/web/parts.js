// Building blocks. Text only ever becomes text: there is no way to hand over markup.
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
  node.append(...children.flat(Infinity).filter((x) => x !== undefined && x !== null && x !== false));
  return node;
}
export const text = (value, given = {}) => el("p", given, value);
export const title = (value) => el("h1", {}, value);
export const head = (value) => el("h2", {}, value);
export const muted = (value) => el("p", { class: "muted" }, value);
// Words of a document. They keep their own direction and stand apart from what KazProof says.
export const quote = (value, given = {}) => el("blockquote", { dir: "auto", ...given }, value);
export const code = (value) => el("code", { dir: "ltr" }, value);
export const button = (label, act, given = {}) => el("button", { type: "button", ...given, on: { click: act } }, label);
export const primary = (label, act, given = {}) => button(label, act, { class: "primary", ...given });
export const link = (label, act, given = {}) => button(label, act, { class: "link", ...given });
export const row = (...children) => el("div", { class: "row" }, ...children);
export const card = (...children) => el("section", { class: "card" }, ...children);
export const tag = (label, kind) => el("span", { class: "tag", data: { kind } }, label);
// A state has a sign and a word, so that color is never the only difference.
const SIGNS = { ok: "✓", warn: "!", error: "✕", off: "○", busy: "…" };
export const state = (tone, label) => el("span", { class: "state", data: { tone } }, el("span", { "aria-hidden": "true" }, SIGNS[tone]), " ", label);
let fields = 0;
export function field(label, input, hint) {
  input.id ||= `field-${++fields}`;
  const told = hint ? el("p", { class: "muted", id: `${input.id}-hint` }, hint) : null;
  if (told) input.setAttribute("aria-describedby", told.id);
  return el("div", { class: "field" }, el("label", { for: input.id }, label), input, told);
}
export const input = (value = "", given = {}) => { const node = el("input", { type: "text", ...given }); node.value = value; return node; };
export function select(choices, value, given = {}) {
  const node = el("select", given, choices.map(([key, label]) => el("option", { value: key }, label)));
  node.value = value;
  return node;
}
export function table(heads, rows) {
  return el("div", { class: "scroll" }, el("table", {}, el("thead", {}, el("tr", {}, heads.map((h) => el("th", { scope: "col" }, h)))), el("tbody", {}, rows.map((r) => el("tr", {}, r.map((c) => el("td", {}, c)))))));
}
// A question that has to be answered before something happens. Resolves with true or false.
export function confirm(titleText, bodies, yes, no) {
  return new Promise((done) => {
    const box = el("dialog", { "aria-labelledby": "ask-title" });
    const end = (answer) => { box.close(); box.remove(); done(answer); };
    box.append(el("h2", { id: "ask-title" }, titleText), ...[bodies].flat(), el("div", { class: "foot" }, button(no, () => end(false)), primary(yes, () => end(true))));
    box.addEventListener("cancel", (event) => { event.preventDefault(); end(false); });
    document.body.append(box);
    box.showModal();
  });
}
