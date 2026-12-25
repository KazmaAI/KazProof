// A dialog to choose a folder or a file of this computer. Any area can open it: `await app.pick({ show: "folders", title, path })` is a path, or null if the person changed their mind.
// `near` begins in the nearest folder that is there, for a path that will only be made. `show` is folders, projects (also project files) or archives (also ZIP files). The server names folders and such files and reads nothing in them.
import { button, code, el, field, input, primary, row, sentence, state, tag } from "./parts.js";

// What Windows copies as a path stands in quotation marks.
export const tidy = (text) => { const found = text.trim(); return found.length > 1 && found.startsWith('"') && found.endsWith('"') ? found.slice(1, -1) : found; };
// A name can hold signs that reorder or hide what stands beside them. They are shown as what they are: something odd.
export const plain = (text) => text.replace(/[\u0000-\u001f\u007f-\u009f\u200e\u200f\u061c\u2028-\u202e\u2066-\u2069]/g, "\ufffd");
// A long path breaks behind a separator and not in the middle of a name.
export const where = (path) => { const node = code(""); node.append(...plain(path).split(/(?<=[\\/])/).flatMap((x) => [el("wbr"), x])); return node; };
export const why = (app, kind, path = "", other = "") => el("div", { class: "why" }, state("error", app.t(`start.why.${kind}`)), path ? el("p", {}, where(path)) : null, other ? el("p", {}, where(other)) : null);

// Says why a folder is a bad place for results, if a service copies it to the internet. It forbids nothing.
export function clouded(app) {
  const node = el("div", { role: "status" });
  let turn = 0;
  return { node, look: app.attempt(async (path) => {
    const mine = ++turn, { cloud } = path ? await app.ask("folders.results", { place: path }) : {};
    if (mine === turn) node.replaceChildren(cloud ? el("p", {}, state("warn", app.t("start.place.cloud", { service: cloud }))) : "");
  }) };
}

export function pick(app, { title = "", show = "folders", path = "", near = false } = {}) {
  return new Promise((done) => {
    const box = el("dialog", { class: "picker", "aria-labelledby": "pick-title" });
    const end = (answer) => { box.close(); box.remove(); done(answer); };
    const places = el("div", { class: "row", role: "group", "aria-label": app.t("start.pick.places") }), said = el("div", { role: "status" }), list = el("ul", { "aria-label": app.t("start.pick.list") });
    const typed = input("", { dir: "ltr", spellcheck: "false", autocomplete: "off" });
    const up = button(app.t("start.pick.up"), () => go(here.up)), take = primary(app.t("start.pick.take"), async () => { if (tidy(typed.value) === here.path || await go(tidy(typed.value))) end(here.path); }); // What stands in the field is what the person means.
    let here = { path: "", up: "" }, turn = 0;

    const entry = (x) => el("li", {}, el("button", { type: "button", tabindex: "-1", on: { click: () => (x.kind === "folder" && !x.project ? go(x.path) : end(x.path)) } },
      el("span", { class: "sign", "aria-hidden": "true" }, x.kind === "folder" ? "▸" : "·"), el("bdi", {}, plain(x.name)), x.project ? tag(app.t("start.pick.project"), "good") : null, x.audit ? tag(app.t("start.pick.audit"), "good") : null, x.link ? tag(app.t("start.pick.link")) : null));

    async function go(to, close = false) {
      const mine = ++turn, before = typed.value;
      let found;
      try { found = await app.ask("folders.list", { show, ...(to ? { path: to } : {}), ...(close ? { near: true } : {}) }); } catch (problem) { said.replaceChildren(state("error", sentence(problem.message))); return false; }
      if (mine !== turn) return false;
      if (found.chosen) { end(found.chosen); return false; }
      if (!places.childElementCount) places.append(...found.places.map((x) => button(x.kind === "drive" ? el("bdi", { dir: "ltr" }, plain(x.name)) : app.t(`start.pick.${x.kind}`), () => go(x.path))));
      // A folder that cannot be shown is said. The list stays where it was, so that nobody is lost.
      if (found.problem) { said.replaceChildren(why(app, found.problem, found.path || to)); if (!here.path) go(""); return false; }
      here = found;
      if (typed.value === before) typed.value = found.path; // Somebody may have pasted a path meanwhile.
      up.disabled = !found.up;
      take.disabled = false;
      list.replaceChildren(...found.entries.map(entry));
      list.querySelector("button")?.setAttribute("tabindex", "0");
      list.scrollTop = 0;
      const fits = show !== "archives" ? null : found.audit ? state("ok", app.t("start.pick.fits")) : found.entries.length ? el("p", { class: "muted" }, app.t("start.pick.unfit")) : null; // The folder itself can be what the person looks for.
      said.replaceChildren(...(fits ? [fits] : []), ...[found.entries.length || found.audit ? "" : app.t(show === "folders" ? "start.pick.empty" : "start.pick.nothing"), found.hidden ? app.t("start.pick.hidden", { count: app.number(found.hidden) }) : "", found.more ? app.t("start.pick.more", { count: app.number(found.more) }) : ""].filter(Boolean).map((x) => el("p", { class: "muted" }, x)));
      return true;
    }
    list.addEventListener("keydown", (event) => {
      const all = [...list.querySelectorAll("button")], at = all.indexOf(document.activeElement);
      const to = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: all.length - 1 }[event.key];
      if (to === undefined || !all[to]) return;
      event.preventDefault();
      all[at]?.setAttribute("tabindex", "-1");
      all[to].setAttribute("tabindex", "0");
      all[to].focus();
    });
    typed.addEventListener("keydown", (event) => { if (event.key === "Enter") { event.preventDefault(); go(tidy(typed.value)); } });
    box.addEventListener("cancel", (event) => { event.preventDefault(); end(null); });
    box.append(el("h2", { id: "pick-title" }, title || app.t(`start.pick.${show}`)), places, field(app.t("start.pick.path"), typed, app.t("start.pick.paste")), row(button(app.t("start.pick.go"), () => go(tidy(typed.value))), up), list, said,
      el("div", { class: "foot" }, button(app.t("start.cancel"), () => end(null)), show === "projects" ? null : take));
    take.disabled = true;
    document.body.append(box);
    box.showModal();
    go(path, near && path !== "");
  });
}
