// The two texts for an agent: one to install KazProof, one to work with it. This page only shows them. It sends them nowhere and starts no agent.
import { busy, button, card, check, choose, copy, details, el, field, head, input, muted, program, row, select, state, text, title, words } from "../parts.js";
import { taught } from "../taught.js";
import { clouded, plain, tidy, where } from "../picker.js";

const TASKS = ["first", "explain", "earlier"], FOLDERS = "folders"; // What stands in the list of projects for documents without one.
const NEW = "KazProof-check"; // The new folder, the same in every language: in Arabic letters, its path would be shown in another order than it has.
const draft = { release: "", open: "", project: null, task: "first", folders: [], languages: ["en"], place: "", proposed: "", name: "", earlier: "" }; // stays while the person looks at other pages

const list = (app, titled, names) => card(el("h3", {}, app.t(titled)), el("ul", {}, names.map((x) => el("li", {}, app.t(x)))));
const both = (app, area, does, never) => el("div", { class: "cards" }, list(app, "agents.does", does.map((x) => `agents.${area}.does.${x}`)), list(app, "agents.never", never.map((x) => `agents.${area}.never.${x}`)));

// The text with its button. `ask` returns what to ask for, or the sentence that says what is still missing. Only the newest answer counts.
// While something changes, no earlier text stays there, because somebody could copy it. A screen reader gets one sentence and not the long text.
function shown(app, name, area, ask) {
  const node = el("div", { class: "told" });
  let turn = 0;
  const refused = (why, problem) => { node.replaceChildren(state("error", app.t(why)), program(plain(problem))); words.tell(app.t(why)); };
  function wait() { turn += 1; node.setAttribute("aria-busy", "true"); node.replaceChildren(busy(app.t("agents.making"))); return turn; }
  async function again() {
    const first = !turn, mine = wait(), given = ask();
    if (typeof given === "string") { node.removeAttribute("aria-busy"); node.replaceChildren(state("off", given)); if (!first) words.tell(given); return; }
    try {
      const answer = await app.ask(name, { language: app.language, ...given }), result = answer.result ?? answer;
      if (mine !== turn) return;
      if (result.problem) { refused(`agents.${result.problem}`, result.detail); return; }
      const place = el("textarea", { class: "paste", rows: 14, readonly: true, spellcheck: "false", lang: app.language, dir: app.language === "ar" ? "rtl" : "ltr" });
      place.value = result.text;
      const take = copy(result.text, app.t(`agents.${area}.copy`));
      if (area === "work") take.className = "primary";
      node.replaceChildren(...[field(app.t(`agents.${area}.text`), place), row(take), muted(app.t("agents.paste")), result.sha256 ? muted(app.t("agents.sum")) : null, result.permissions && given.project ? muted(app.t("agents.permissions")) : null,
        result.more?.length ? state("warn", app.t("agents.more", { more: result.more.map((x) => app.t(`agents.more.${x}`)).join(app.language === "ar" ? "، " : ", ") })) : null].filter(Boolean));
      if (!first) words.tell(app.t("agents.ready"));
    } catch (problem) {
      if (mine !== turn) return;
      refused(area === "work" ? "agents.refused" : "agents.install.refused", problem.message);
    } finally { if (mine === turn) node.removeAttribute("aria-busy"); }
  }
  return { node, again, wait };
}

// A path to type or to choose.
function path(app, label, value, { show, titled, hint, near = false, changed }) {
  const typed = input(value, { dir: "ltr", spellcheck: "false", autocomplete: "off", on: { change: () => changed(tidy(typed.value)) } });
  const open = button(app.t("agents.choose"), app.attempt(async () => { const found = await app.pick({ show, title: titled, path: tidy(typed.value), near }); if (found !== null) { typed.value = found; changed(found); } }), { "aria-label": `${app.t("agents.choose")} ${label}` });
  const node = field(label, typed, hint);
  typed.after(open);
  node.classList.add("path");
  return node;
}

function install(app) {
  const told = shown(app, "agents.install", "install", () => (draft.release ? { folder: draft.release } : {}));
  told.again();
  return [text(app.t("agents.install.about")), both(app, "install", ["check", "install", "tell"], ["download", "rights", "read"]),
    path(app, app.t("agents.release"), draft.release, { show: "folders", titled: app.t("agents.release.pick"), hint: app.t("agents.release.hint"), changed: (x) => { draft.release = x; told.again(); } }), told.node];
}

async function work(app, wanted) {
  const usable = app.projects.filter((x) => !x.problem), ids = [...usable.map((x) => x.id), FOLDERS];
  const other = draft.open !== app.project; // Another project was opened since the last time, so that one is meant. A choice on this page holds until then.
  draft.open = app.project;
  draft.project = [wanted, other ? app.project : draft.project, draft.project, app.project, ids[0]].find((x) => ids.includes(x));
  draft.name ||= NEW;
  const about = el("div"), told = shown(app, "agents.work", "work", asked), begun = {};
  // Whether there is a check that could be explained.
  async function learn(id) { if (id !== FOLDERS && !(id in begun)) try { begun[id] = (await app.ask("projects.state", { project: id })).begun; } catch { begun[id] = false; } }
  function asked() {
    const more = draft.task === "earlier" ? { earlier: draft.earlier } : {};
    if (draft.project !== FOLDERS && draft.task === "earlier" && !draft.earlier) return app.t("agents.missing.earlier");
    if (draft.project !== FOLDERS) return { project: draft.project, task: draft.task, ...more };
    const part = (decides) => draft.folders.filter((x) => x.decides === decides).map((x) => x.path);
    if (!part(false).length) return app.t("agents.missing.folders");
    if (!draft.languages.length) return app.t("agents.missing.languages");
    if (draft.task === "earlier" && !draft.earlier) return app.t("agents.missing.earlier");
    return { task: draft.task, documents: part(false), deciding: part(true), languages: draft.languages, place: draft.place, name: draft.name, ...more };
  }
  // Other documents can lie on another drive. What the person chose stays.
  async function propose() {
    if (draft.project !== FOLDERS) return;
    const { place } = await app.ask("folders.results", { folders: draft.folders.map((x) => x.path) });
    if (!draft.place || draft.place === draft.proposed) draft.place = place;
    draft.proposed = place;
  }
  const changed = async () => { told.wait(); await learn(draft.project); await propose(); draw(); await told.again(); };
  function folders() {
    const copied = clouded(app);
    copied.look(draft.place);
    const add = async () => { const found = await app.pick({ show: "folders", title: app.t("agents.folders.pick"), path: draft.folders.at(-1)?.path ?? "" }); if (found === null) return; if (!draft.folders.some((x) => x.path === found)) draft.folders.push({ path: found, decides: false }); await changed(); about.querySelector("[data-add]")?.focus(); };
    const decides = (x) => { const box = check(app.t("agents.folders.decides"), x.decides, (on) => { x.decides = on; told.again(); }); box.querySelector("input").setAttribute("aria-label", `${app.t("agents.folders.decides")}: ${plain(x.path)}`); return box; };
    const one = (x) => el("li", {}, row(where(x.path), decides(x), button(app.t("agents.remove"), async () => { draft.folders = draft.folders.filter((y) => y !== x); await changed(); about.querySelector("[data-add]")?.focus(); }, { class: "link", "aria-label": `${app.t("agents.remove")}: ${plain(x.path)}` })));
    const named = new Intl.DisplayNames([app.language], { type: "language" });
    const speaks = (x) => check(named.of(x), draft.languages.includes(x), (on) => { draft.languages = ["en", "ar"].filter((y) => (y === x ? on : draft.languages.includes(y))); told.again(); });
    return [el("h3", {}, app.t("agents.folders")), draft.folders.length ? el("ul", { class: "rows" }, draft.folders.map(one)) : muted(app.t("agents.folders.none")), row(button(app.t("agents.folders.add"), app.attempt(add), { data: { add: "" } })),
      el("fieldset", { class: "choose" }, el("legend", {}, app.t("agents.languages")), ["en", "ar"].map(speaks)),
      field(app.t("agents.place.name"), input(draft.name, { dir: "auto", maxlength: 120, on: { change: (e) => { draft.name = e.target.value.trim(); told.again(); } } }), app.t("agents.place.about")),
      path(app, app.t("agents.place"), draft.place, { show: "folders", near: true, titled: app.t("agents.place"), changed: (x) => { draft.place = x; copied.look(x); told.again(); } }), copied.node];
  }
  function draw() {
    const tasks = TASKS.filter((x) => x !== "explain" || begun[draft.project]);
    if (!tasks.includes(draft.task)) draft.task = tasks[0];
    about.replaceChildren(...[draft.project === FOLDERS ? folders() : [], choose(app.t("agents.task"), tasks.map((x) => [x, app.t(`agents.task.${x}`), app.t(`agents.task.${x}.about`)]), draft.task, async (x) => { draft.task = x; await changed(); about.querySelector(`input[value=${x}]`)?.focus(); }),
      draft.task === "earlier" ? path(app, app.t("agents.earlier"), draft.earlier, { show: "archives", titled: app.t("agents.earlier.pick"), changed: (x) => { draft.earlier = x; told.again(); } }) : []].flat());
  }
  const about_ = select([...usable.map((x) => [x.id, plain(x.folder)]), [FOLDERS, app.t("agents.project.none")]], draft.project, { on: { change: (e) => { draft.project = e.target.value; changed(); } } });
  await learn(draft.project);
  await propose();
  draw();
  await told.again();
  return el("section", {}, head(app.t("agents.work")), text(app.t("agents.work.about")), field(app.t("agents.project"), about_), about, told.node, both(app, "work", ["read", "check", "tell"], ["decide", "change", "promise"]), muted(app.t("agents.border")));
}

export const pages = [
  { path: "/agents", title: "agents.title", icon: "agent", hidden: true, async show(root, app, rest) {
    root.classList.add("agents");
    root.append(title(app.t("agents.title")), text(app.t("agents.lead")), muted(app.t("agents.trust")), el("section", {}, head(app.t("agents.skill")), taught(app, app.t("agents.skill.first"))), await work(app, rest), details(app.t("agents.install"), () => install(app)));
  } },
];
