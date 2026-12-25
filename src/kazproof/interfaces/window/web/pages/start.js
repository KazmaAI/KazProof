// The first pages: projects, a new check in steps, a project that exists, an earlier audit, the example.
import { button, card, confirm, el, field, head, input, link, muted, primary, program, row, select, sentence, source as called_, state, tag, text, title } from "../parts.js";
import { layouts, told as told_ } from "../pairs.js";
import { clouded, plain, tidy, where, why } from "../picker.js";
import { cause } from "./results.js";

const STEPS = ["documents", "decides", "languages", "pairs", "place", "summary"];
const steps_ = () => STEPS.filter((x) => x !== "pairs" || draft.languages.length > 1); // One language needs no pairs.
const MORE = ["fr", "de", "es", "it", "pt", "nl", "tr", "ru", "uk", "pl", "fa", "ur", "he", "hi", "id", "zh", "ja", "ko"]; // KazProof compares only figures, code and links in them.
const FEW = 8; // projects that are shown at first
const fresh = (own = document.documentElement.lang === "ar" ? "ar" : "en") => ({ folders: [], languages: [own], main: own, place: "", proposed: "", name: "", pairs: "", asked: "", picked: false }); // Most people read the window in the language of their documents.
let draft = fresh(); // stays while the person goes back and forth
let done = null; // the check that was just made, and what its first run found

const named = (app, tagOf) => new Intl.DisplayNames([app.language], { type: "language" }).of(tagOf);
// Like `append`, but what is left out is left out.
const put = (node, ...children) => node.append(...children.flat(Infinity).filter((x) => x !== null && x !== undefined && x !== false && x !== ""));
const foot = (...buttons) => el("div", { class: "foot" }, ...buttons);
const said = () => el("div", { role: "alert", class: "alert" });
const reason = (problem) => program(plain(problem)); // words of the program itself
const field_ = (value, given = {}) => input(value, { dir: "ltr", spellcheck: "false", autocomplete: "off", ...given });
const inside = (place, name) => (place ? `${place.replace(/[\\/]+$/, "")}${place.includes("\\") ? "\\" : "/"}${name}` : name);

// A path to type or to choose. `value()` is what stands in it now.
function chooser(app, label, value, { show, titled, hint, near = false, changed = () => {} } = {}) {
  const typed = field_(value, { on: { input: () => changed() } });
  const open = button(app.t("start.choose"), async () => { const found = await app.pick({ show, title: titled ?? label, path: tidy(typed.value), near }); if (found !== null) { typed.value = found; changed(); } typed.focus(); });
  const node = field(label, typed, hint);
  const line = el("div", { class: "path k-path" });
  typed.replaceWith(line);
  line.append(typed, open);
  return { node, value: () => tidy(typed.value) };
}

// Who acts stands beside every decision, so the window asks once and before the first one.
function person(app) {
  const typed = input("", { autocomplete: "name", maxlength: "200" });
  const save = async () => { if (!typed.value.trim()) { typed.focus(); return; } await app.settings({ person: typed.value.trim() }); };
  typed.addEventListener("keydown", (event) => { if (event.key === "Enter") app.attempt(save)(); });
  return card(head(app.t("start.person.title")), field(app.t("start.person.name"), typed, app.t("start.person.why")), button(app.t("start.person.save"), app.attempt(save)));
}

function project(app, x) {
  const about = el("div", { class: "about" });
  const forget = async () => {
    if (!await confirm(app.t("start.forget.title"), [text(app.t("start.forget.text")), el("p", {}, where(x.path))], app.t("start.forget"), app.t("start.cancel"))) return;
    await app.ask("projects.forget", { project: x.id });
    app.say(app.t("start.forgotten"));
    app.go("/");
  };
  const node = card(row(link(plain(x.folder), () => app.go(`/project/${x.id}`), { class: "link name", dir: "auto" }), x.name !== x.folder && !x.problem ? el("span", { class: "muted" }, el("bdi", {}, x.name)) : null, el("span", { class: "gap" }), link(app.t("start.forget"), app.attempt(forget), { "aria-label": `${app.t("start.forget")}: ${plain(x.folder)}` })), el("p", {}, where(x.path)), about);
  app.ask("projects.state", { project: x.id }).then((found) => {
    if (found.problem) put(about, el("p", {}, state("warn", app.t(`start.state.${found.problem}`))), ["folders", "permissions"].includes(found.problem) ? button(app.t("start.state.choose"), () => app.go(`/folders/${x.id}`)) : null, found.problem === "broken" ? reason(found.detail) : null);
    else if (!found.begun) put(about, muted(app.t("start.state.fresh")), button(app.t("start.state.run"), app.attempt(async () => { done = { id: x.id, folder: x.folder }; await first(app); })));
  }).catch((problem) => put(about, state("warn", sentence(problem.message))));
  return node;
}

function projects(root, app) {
  put(root, title(app.t("start.projects")), muted(app.t("start.lead")));
  if (app.lost) put(root, state("warn", app.t("start.lost")));
  if (!app.person) put(root, person(app));
  const ways = row(primary(app.t("start.new.go"), () => { draft = fresh(); app.go("/new"); }), button(app.t("start.open"), () => app.go("/open")), button(app.t("start.import"), () => app.go("/import")), button(app.t("start.example.try"), () => app.go("/example")), button(app.t("agents.title"), () => app.go("/agents")));
  if (!app.projects.length) { put(root, card(head(app.t("start.none")), text(app.t("start.none.why")), ways)); return; }
  const rest = app.projects.slice(FEW), list = el("div", {}, app.projects.slice(0, FEW).map((x) => project(app, x)));
  put(root, ways, head(app.t("start.recent")), list);
  if (rest.length) { const more = button(app.t("start.all"), () => { list.append(...rest.map((x) => project(app, x))); more.remove(); }); put(root, more); }
}

// A new check -------------------------------------------------------------------------------

// Folders in a chosen one whose names say that their documents are old or unfinished. A person says of each whether it is left out.
const gone = (x) => (x.holds.old ?? []).filter((y) => x.old[y.path] === "out");
const asked = (more = {}) => {
  const several = draft.languages.length > 1;
  const part = (decides) => draft.folders.filter((x) => x.decides === decides).map((x) => ({ path: x.path, ...(several && x.language && draft.languages.includes(x.language) ? { language: x.language } : {}), ...(gone(x).length ? { without: gone(x).map((y) => y.path) } : {}) }));
  return { documents: part(false), deciding: part(true), ...more };
};
const spoken = () => [draft.main, ...draft.languages.filter((x) => x !== draft.main)];
const whole = () => asked({ place: draft.place, name: draft.name, languages: spoken(), ...(draft.pairs && draft.languages.length > 1 ? { pairs: draft.pairs } : {}) });
const called = (app) => { const names = asked().documents.map((x) => plain(x.path.split(/[\\/]/).filter(Boolean).at(-1))); return (source) => names[source === "documents" ? 0 : Number(source.split("-").at(-1)) - 1] ?? source; }; // The person knows the folder and not the name that the program gives it.

async function fits(app, alert, given) {
  const { obstacles } = await app.ask("projects.plan", given);
  alert.replaceChildren(...obstacles.map((x) => why(app, x.kind, x.path, x.other)));
  return !obstacles.length;
}

function holds(app, x) {
  const n = (count) => app.number(count), lines = [];
  if (x.documents) lines.push(state("ok", app.t(x.more ? "start.holds.many" : "start.holds", { count: n(x.documents) })));
  else lines.push(state("warn", app.t(x.more ? "start.holds.large" : "start.holds.none")));
  if (x.foreign) lines.push([state("warn", app.t("start.holds.foreign", { count: n(x.foreign) })), el("ul", {}, x.unreadable.map((y) => el("li", {}, where(y)))), x.foreign > x.unreadable.length ? muted(app.t("start.done.more", { count: n(x.foreign - x.unreadable.length) })) : null]);
  if (x.more && x.documents) lines.push(state("warn", app.t("start.holds.large")));
  if (x.link) lines.push(muted(app.t("start.holds.link")));
  return lines.map((line) => el("div", {}, line));
}

const pages_ = {
  documents(app, body, alert) {
    const list = el("div");
    const draw = () => list.replaceChildren(...draft.folders.map((x) => card(row(el("p", {}, where(x.path)), el("span", { class: "gap" }), link(app.t("start.remove"), () => { draft.folders = draft.folders.filter((y) => y !== x); alert.replaceChildren(); draw(); }, { "aria-label": `${app.t("start.remove")}: ${plain(x.path)}` })), holds(app, x.holds))));
    let looking = Promise.resolve(); // A folder that is still being looked at. "Next" waits for it, or it would judge the list without this folder.
    const add = () => { const run = taken(); looking = run.catch(() => {}); return run; };
    const taken = async () => {
      const beside = (draft.folders.at(-1)?.path ?? "").replace(/[^\\/]+[\\/]*$/, ""), path = await app.pick({ title: app.t("start.documents.pick"), path: beside }); // The next folder mostly lies beside the last one, and not in it.
      if (path === null) return;
      const found = await app.ask("folders.look", { path });
      if (found.problem) { alert.replaceChildren(why(app, found.problem, path)); return; }
      if (draft.folders.some((x) => x.path === found.path)) { alert.replaceChildren(why(app, "twice", found.path)); return; }
      const own = ["en", "ar"].includes(found.language) && found.languages.every((x) => x === found.language) ? found.language : ""; // A folder called Arabic. The step about languages shows it, and it can be changed there.
      draft.folders.push({ path: found.path, decides: false, language: own, holds: found, old: {} });
      for (const x of [...found.languages, ...(own ? [own] : [])]) if (!draft.languages.includes(x)) draft.languages.push(x); // Whoever does not want it takes the tick away.
      alert.replaceChildren();
      draw();
    };
    draw();
    put(body, text(app.t("start.documents.text")), muted(app.t("start.documents.safe")), list, button(app.t("start.documents.add"), app.attempt(add)));
    return async () => { await looking; if (!draft.folders.length) { alert.replaceChildren(state("error", app.t("start.documents.missing"))); return false; } return fits(app, alert, asked()); };
  },
  decides(app, body, alert) {
    const boxes = draft.folders.map((x) => { const box = el("input", { type: "checkbox", checked: x.decides, on: { change: () => { x.decides = box.checked; alert.replaceChildren(); } } }); return el("label", { class: "choice" }, box, where(x.path)); });
    const old = draft.folders.flatMap((x) => (x.holds.old ?? []).map((y) => [x, y]));
    const ask = ([x, y], n) => el("fieldset", { data: { old: y.path } }, el("legend", {}, where(inside(x.path, y.path)), " ", y.documents ? el("span", { class: "muted" }, app.t("start.old.holds", { count: app.number(y.documents) })) : null),
      ["out", "in"].map((z) => el("label", { class: "choice" }, el("input", { type: "radio", name: `old-${n}`, value: z, checked: x.old[y.path] === z, on: { change: () => { x.old[y.path] = z; alert.replaceChildren(); } } }), app.t(`start.old.${z}`))));
    put(body, text(app.t("start.decides.text")), muted(app.t("start.decides.none")), el("fieldset", {}, el("legend", {}, app.t("start.decides.legend")), boxes), draft.folders.length < 2 ? muted(app.t("start.decides.one")) : null,
      old.length ? [head(app.t("start.old")), text(app.t("start.old.text")), old.map(ask)] : null);
    return () => {
      if (draft.folders.every((x) => x.decides)) { alert.replaceChildren(state("error", app.t("start.decides.all"))); return false; }
      const open = old.findIndex(([x, y]) => !x.old[y.path]);
      if (open >= 0) { alert.replaceChildren(state("error", app.t("start.old.missing"))); body.querySelector(`input[name=old-${open}]`).focus(); return false; }
      return true;
    };
  },
  async languages(app, body, alert) {
    let orders = {}, turn = 0, looking = Promise.resolve();
    // With which main language most documents find their counterpart. The program proposes it, and whoever chooses another one is told what that costs.
    const look = async () => {
      const mine = ++turn, found = draft.languages.length > 1 ? (await app.ask("folders.pairs", { ...asked(), languages: spoken() })) : { orders: {}, first: "" };
      if (mine !== turn) return;
      orders = found.orders;
      if (found.first && !draft.picked) draft.main = found.first;
      if (body.childElementCount) draw();
    };
    const again = () => { looking = look().catch((problem) => console.warn(problem)); }; // The step can be answered without it.
    const reason_ = () => {
      const n = (x) => app.number(orders[x] ?? 0), best = draft.languages.reduce((x, y) => ((orders[y] ?? 0) > (orders[x] ?? 0) ? y : x), draft.main), least = Math.min(...draft.languages.map((x) => orders[x] ?? 0));
      if (best !== draft.main) return state("warn", app.t("start.languages.better", { first: named(app, best), more: n(best), main: named(app, draft.main), count: n(draft.main) }));
      return (orders[best] ?? 0) > least ? muted(app.t("start.languages.most", { language: named(app, best), count: n(best) })) : null;
    };
    const draw = () => {
      const known = ["en", "ar", ...draft.languages.filter((x) => !["en", "ar"].includes(x))], several = draft.languages.length > 1;
      const toggle = (x, on) => { draft.languages = known.filter((y) => (y === x ? on : draft.languages.includes(y))); if (!draft.languages.includes(draft.main)) draft.main = draft.languages[0] ?? ""; alert.replaceChildren(); draw(); again(); };
      const other = select([["", app.t("start.languages.add")], ...MORE.filter((x) => !draft.languages.includes(x)).map((x) => [x, named(app, x)])], "", { "aria-label": app.t("start.languages.add"), on: { change: (event) => { if (event.target.value) { draft.languages.push(event.target.value); draft.main ||= event.target.value; draw(); again(); } } } });
      const parts = [text(app.t("start.languages.text")), el("fieldset", {}, el("legend", {}, app.t("start.languages.legend")), known.map((x) => el("label", { class: "choice" }, el("input", { type: "checkbox", value: x, checked: draft.languages.includes(x), on: { change: (event) => toggle(x, event.target.checked) } }), named(app, x))), other)], seen = draft.folders.flatMap((x) => x.holds.languages).filter((x, n, all) => all.indexOf(x) === n);
      if (seen.length) parts.push(muted(app.t("start.languages.seen", { languages: new Intl.ListFormat(app.language).format(seen.map((x) => named(app, x))) })));
      if (draft.languages.some((x) => !["en", "ar"].includes(x))) parts.push(state("warn", app.t("start.languages.few")));
      if (several) parts.push(el("fieldset", {}, el("legend", {}, app.t("start.languages.main")), draft.languages.map((x) => el("label", { class: "choice" }, el("input", { type: "radio", name: "main", value: x, checked: draft.main === x, on: { change: () => { draft.main = x; draft.picked = true; draw(); } } }), named(app, x)))), el("div", { role: "status" }, reason_()), head(app.t("start.languages.folders")), muted(app.t("start.languages.how")),
        ...draft.folders.map((x) => { const choice = select([["", app.t("start.languages.names")], ...draft.languages.map((y) => [y, app.t("start.languages.all", { language: named(app, y) })])], draft.languages.includes(x.language) ? x.language : "", { on: { change: (event) => { x.language = event.target.value; again(); } } }); const node = field("", choice); node.querySelector("label").append(where(x.path)); return node; }));
      const focus = body.contains(document.activeElement) && document.activeElement.matches("input") ? [document.activeElement.type, document.activeElement.value] : null;
      body.replaceChildren(...parts);
      if (focus) [...body.querySelectorAll("input")].find((x) => x.type === focus[0] && x.value === focus[1])?.focus();
    };
    await look().catch((problem) => console.warn(problem));
    draw();
    return async () => { await looking; if (!draft.languages.length) { alert.replaceChildren(state("error", app.t("start.languages.missing"))); return false; } return true; };
  },
  async pairs(app, body, alert) {
    const given = { ...asked(), languages: spoken() }, found = await app.ask("folders.pairs", given);
    if (draft.asked !== JSON.stringify(given)) { draft.asked = JSON.stringify(given); draft.pairs = ""; } // An answer counts for what was shown.
    if (!found.found) {
      draft.pairs = "";
      if (found.first) { // Documents without a sign count as the main language, and here that is another one.
        const names = { first: named(app, found.first), main: named(app, draft.main) };
        put(body, text(app.t("start.pairs.first", names)), button(app.t("start.pairs.first.do", names), () => { draft.main = found.first; app.go("/new/pairs"); }), muted(app.t("start.pairs.none.next")));
        return () => true;
      }
      put(body, text(app.t("start.pairs.none")), told_(app, found, called(app)), muted(app.t("start.pairs.none.next")), layouts(app));
      return () => true;
    }
    const more = found.first ? { first: named(app, found.first), main: named(app, draft.main), more: app.number(found.orders[found.first]), count: app.number(found.orders[draft.main] ?? 0) } : null;
    put(body, text(app.t("start.pairs.text")), more ? card(state("warn", app.t("start.languages.better", more)), row(button(app.t("start.pairs.first.do", more), () => { draft.main = found.first; app.go("/new/pairs"); }))) : null, told_(app, found, called(app)),
      el("fieldset", {}, el("legend", {}, app.t("start.pairs.legend")), ["yes", "no"].map((x) => el("label", { class: "choice" }, el("input", { type: "radio", name: "pairs", value: x, checked: draft.pairs === x, on: { change: () => { draft.pairs = x; alert.replaceChildren(); } } }), app.t(`start.pairs.${x}`)))), muted(app.t("start.pairs.later")));
    return () => { if (!draft.pairs) { alert.replaceChildren(state("error", app.t("start.pairs.missing"))); return false; } return true; };
  },
  async place(app, body, alert) {
    const { place: proposed } = await app.ask("folders.results", { folders: draft.folders.map((x) => x.path) });
    if (!draft.place || draft.place === draft.proposed) draft.place = proposed; // Other documents can lie on another drive. What the person chose stays.
    draft.proposed = proposed;
    draft.name ||= app.t("start.place.default");
    const name = input(draft.name, { dir: "auto", maxlength: "120" }), made = el("p"), person_ = app.person ? null : input("", { autocomplete: "name", maxlength: "200" });
    const place = chooser(app, app.t("start.place.where"), draft.place, { show: "folders", near: true, hint: app.t("start.place.hint"), changed: () => draw() });
    const copied = clouded(app);
    const draw = () => { draft.place = place.value(); copied.look(draft.place); draft.name = name.value.trim(); made.replaceChildren(app.t("start.place.made"), " ", where(inside(draft.place, draft.name))); };
    name.addEventListener("input", draw);
    draw();
    put(body, text(app.t("start.place.text")), field(app.t("start.place.name"), name), place.node, copied.node, made, person_ ? field(app.t("start.person.name"), person_, app.t("start.person.why")) : "");
    return async () => {
      if (!await fits(app, alert, whole())) return false;
      if (person_?.value.trim()) Object.assign(app, await app.ask("person.set", { person: person_.value.trim() }), { language: app.language, look: app.look });
      return true;
    };
  },
  async summary(app, body, alert) {
    const plan = await app.ask("projects.plan", whole());
    alert.replaceChildren(...plan.obstacles.map((x) => why(app, x.kind, x.path, x.other)));
    const names = spoken().map((x) => named(app, x));
    put(body, card(head(app.t("start.summary.read")), muted(app.t("start.summary.allow")), draft.folders.map((x) => el("div", { class: "folder" }, tag(app.t(x.decides ? "start.decides.yes" : "start.decides.no"), x.decides ? "decide" : "info"), " ", where(x.path), (x.holds.old ?? []).map((y) => el("div", { class: "muted" }, app.t(`start.summary.old.${x.old[y.path] ?? "in"}`), " ", where(y.path), y.documents ? [" · ", app.t("start.old.holds", { count: app.number(y.documents) })] : null))))),
      card(head(app.t("start.languages")), text(new Intl.ListFormat(app.language).format(names)), names.length > 1 ? muted(app.t(`start.summary.pairs.${draft.pairs || "none"}`)) : null),
      card(head(app.t("start.summary.made")), el("p", {}, where(plan.folder || inside(draft.place, draft.name))), muted(app.t("start.summary.note")), plan.permissions ? el("p", {}, where(plan.permissions)) : null),
      muted(app.t("start.summary.next")));
    return async () => {
      if (!await fits(app, alert, whole())) return false;
      const { result } = await app.start("projects.new", whole(), { title: app.t("start.making") });
      done = { id: result.id, folder: result.folder };
      draft = fresh();
      await first(app);
      return false; // It is on another page already.
    };
  },
};

async function first(app) {
  Object.assign(done, { found: null, failed: "" });
  try { done.found = (await app.start("projects.first", { project: done.id }, { title: app.t("start.running") })).result; } catch (problem) { done.failed = problem.code === 130 ? "stopped" : "failed"; done.why = problem.message; }
  await app.names(done.id);
  app.go("/new/done");
}

function finished(root, app) {
  if (!done) { app.go("/"); return; }
  const { id, folder, found, failed } = done, again = button(app.t("start.done.again"), app.attempt(() => first(app)));
  put(root, title(app.t(failed ? `start.done.${failed}` : "start.done")), el("p", { class: "muted" }, el("bdi", {}, plain(folder))));
  if (failed) { put(root, text(app.t(failed === "stopped" ? "start.done.halted" : "start.done.kept")), failed === "failed" ? reason(done.why) : null, foot(button(app.t("start.done.overview"), () => app.go(`/project/${id}`)), primary(app.t("start.done.again"), app.attempt(() => first(app))))); return; }
  const points = found.decide; // as many as Review lists. After another check some findings can be in the corrections already
  const lines = [["start.done.statements", found.statements], ["start.done.points", found.differences], ...[["start.done.findings", found.findings], ["start.done.questions", found.questions]].filter(([, n]) => n), ["start.done.unread", found.unread]];
  put(root, card(el("dl", { class: "numbers" }, lines.map(([key, n]) => el("div", {}, el("dt", {}, app.t(key)), el("dd", {}, app.number(n)))))));
  put(root, found.statements ? (found.judge ? null : points ? text(app.t(found.differences ? "start.done.look" : "start.done.decide")) : text(app.t("start.done.nothing"))) : el("p", {}, state("warn", app.t("start.done.empty"))));
  const said = [...found.files.flatMap((x) => (x.why.length ? x.why : [{ reason: "" }])), ...found.gaps], misfit = said.some((x) => x.reason === "language"), others = said.some((x) => x.reason !== "language") || found.unread > found.files.length;
  const told = (x) => cause(app, { ...x, detail: plain(x.detail) });
  if (misfit) put(root, card(state("warn", app.t("start.done.language")), text(app.t("start.done.language.fix"))));
  if (found.unread || found.gaps.length) put(root, card(head(app.t("start.done.gaps")), el("ul", {}, found.files.map((x) => el("li", {}, x.decides ? [tag(app.t("start.decides.yes"), "decide"), " "] : null, where(`${called_(x.source)}/${x.path}`), " ", x.why.length ? [["missing", "picture"].includes(x.state) ? app.t(`results.state.${x.state}`) : null, x.why.map((y) => el("div", {}, told(y)))] : app.t(`results.state.${x.state}`))), found.gaps.map((x) => el("li", {}, where([called_(x.source), x.subject].filter((y, n) => y && y !== "*" && !(n && y === x.source)).join(" ")), " ", told(x)))), found.unread > found.files.length ? muted(app.t("start.done.more", { count: app.number(found.unread - found.files.length) })) : null, others ? muted(app.t("start.done.fix")) : null));
  const languages = () => app.go(`/project/${id}/settings/languages`), look = misfit || found.judge ? button : primary;
  if (found.judge) put(root, card(text(app.t("judge.found", { count: app.number(found.judge) })), muted(app.t("judge.next"))));
  put(root, foot(again, button(app.t("start.done.overview"), () => app.go(`/project/${id}`)), misfit ? primary(app.t("start.done.languages"), languages) : null, points ? look(app.t(found.differences ? "start.done.review" : "results.review"), () => app.go(`/project/${id}/review`)) : null, found.judge ? (misfit ? button : primary)(app.t("judge.next.go"), () => app.go(`/project/${id}/judge`)) : null));
  if (!points && !found.judge && !misfit) { const last = root.lastElementChild.lastElementChild; last.classList.add("primary"); }
}

async function steps(root, app, rest) {
  if (rest === "done") { finished(root, app); return; }
  const STEPS = steps_(), at = Math.max(0, STEPS.indexOf(rest));
  if (at > 0 && !draft.folders.length) { app.go("/new"); return; } // The page was loaded anew, and with it the choice is gone.
  if (at > STEPS.indexOf("languages") && !draft.languages.length) { app.go("/new/languages"); return; } // Also if somebody goes forward in the browser.
  const go = (n) => app.go(n ? `/new/${STEPS[n]}` : "/new");
  const list = el("ol", { class: "steps", "aria-label": app.t("start.steps") }, STEPS.map((x, n) => el("li", { "aria-current": n === at ? "step" : undefined, data: { state: n < at ? "done" : n === at ? "now" : "later" } }, el("span", { class: "sign", "aria-hidden": "true" }, n < at ? "✓" : app.number(n + 1)), n < at ? link(app.t(`start.${x}`), () => go(n)) : el("span", {}, app.t(`start.${x}`)))));
  const body = el("div"), alert = said();
  const next = await pages_[STEPS[at]](app, body, alert);
  const last = at === STEPS.length - 1;
  put(root, title(app.t("start.new")), el("div", { class: "setup" }, list, el("section", { "aria-labelledby": "step" }, el("h2", { id: "step" }, app.t(`start.${STEPS[at]}.title`)), body, alert,
    foot(button(app.t(at ? "start.back" : "start.cancel"), () => (at ? go(at - 1) : app.go("/"))), primary(app.t(last ? "start.summary.go" : "start.next"), app.attempt(async () => { if (await next()) app.go(`/new/${steps_()[at + 1]}`); }))))));
}

// A project that exists -----------------------------------------------------------------------

async function open(root, app) {
  const alert = said();
  const path = chooser(app, app.t("start.open.path"), "", { show: "projects", titled: app.t("start.pick.projects"), hint: app.t("start.pick.paste"), changed: () => alert.replaceChildren() });
  const act = async () => {
    if (!path.value()) { alert.replaceChildren(state("error", app.t("start.open.missing"))); return; }
    const found = await app.ask("projects.find", { path: path.value() });
    if (found.problem) { alert.replaceChildren(why(app, found.problem, path.value()), ...(found.detail ? [reason(found.detail)] : [])); return; }
    const told = await app.ask("projects.open", { path: found.path }), { problem } = await app.ask("projects.state", { project: told.id });
    app.go(["folders", "permissions"].includes(problem) ? `/folders/${told.id}` : `/project/${told.id}`);
  };
  put(root, title(app.t("start.open")), text(app.t("start.open.text")), path.node, alert, foot(button(app.t("start.cancel"), () => app.go("/")), primary(app.t("start.open.go"), app.attempt(act))));
}

async function folders(root, app, id) {
  const found = await app.ask("projects.state", { project: id }), alert = said();
  put(root, title(app.t("start.folders")));
  if (["gone", "broken"].includes(found.problem)) { put(root, state("error", app.t(`start.state.${found.problem}`)), found.detail ? reason(found.detail) : null, foot(primary(app.t("app.home"), () => app.go("/")))); return; }
  const outside = found.folders.filter((x) => x.elsewhere), here = found.folders.filter((x) => !x.elsewhere && x.problem);
  if (outside.length) put(root, text(app.t("start.folders.text")), muted(app.t("start.documents.safe")));
  else if (!here.length) put(root, text(app.t("start.folders.none")));
  if (found.problem === "permissions") put(root, state("warn", app.t("start.state.permissions")), reason(found.detail));
  const rows = outside.map((x) => { const label = `${app.t(x.decides ? "start.decides.yes" : "start.decides.no")} (${x.name})`; const path = chooser(app, label, x.path, { show: "folders", changed: () => alert.replaceChildren() }); return { x, path, node: card(path.node, x.problem ? state("warn", app.t(`start.why.${x.problem}`)) : state("ok", app.t("start.folders.there"))) }; });
  put(root, ...rows.map((x) => x.node), ...here.map((x) => card(state("error", app.t("start.folders.lost")), el("p", {}, where(x.path)))), alert);
  const act = async () => {
    const given = rows.filter((x) => x.path.value());
    if (given.length < rows.length) { alert.replaceChildren(state("error", app.t("start.folders.missing"))); return; }
    for (const x of given) { const { problem } = await app.ask("folders.look", { path: x.path.value() }); if (problem) { alert.replaceChildren(why(app, problem, x.path.value())); return; } }
    await app.start("folders.permit", { project: id, folders: given.map((x) => ({ source: x.x.source, path: x.path.value() })) }, { title: app.t("start.folders.saving") });
    app.say(app.t("start.folders.saved"));
    app.go(`/project/${id}`);
  };
  put(root, rows.length ? foot(button(app.t("start.cancel"), () => app.go("/")), primary(app.t("start.folders.save"), app.attempt(act))) : foot(primary(app.t("app.home"), () => app.go("/"))));
}

// An earlier audit -----------------------------------------------------------------------------

async function earlier(root, app, id) {
  put(root, title(app.t("start.import")), text(app.t("start.import.text")));
  const usable = app.projects.filter((x) => !x.problem);
  if (!usable.length) { put(root, state("warn", app.t("start.import.none")), foot(button(app.t("start.cancel"), () => app.go("/")), button(app.t("start.open"), () => app.go("/open")), primary(app.t("start.new.go"), () => { draft = fresh(); app.go("/new"); }))); return; }
  const into = select(usable.map((x) => [x.id, plain(x.folder)]), usable.some((x) => x.id === id) ? id : usable[0].id), alert = said(), told = el("div", { "aria-live": "polite" });
  const spaces = el("div"), more = el("details"), name = input("", { dir: "auto", maxlength: "100" }), keep = el("input", { type: "checkbox" });
  let maps = {}, sources = [];
  const divided = new Map(), parts = el("div"); // Which source holds the paths that begin with a folder of the earlier audit.
  let ready = true; // Only a project that was checked once can take it in.
  const again = () => { told.replaceChildren(); alert.replaceChildren(...(ready ? [] : [state("warn", app.t("start.import.fresh"))])); buttons.replaceChildren(cancel, ready ? look : primary(app.t("start.done.overview"), () => app.go(`/project/${into.value}`))); };
  const archive = chooser(app, app.t("start.import.where"), "", { show: "archives", titled: app.t("start.pick.archives"), hint: app.t("start.import.hint"), changed: () => again() });
  const draw = async () => {
    const { folders: rows, made } = await app.ask("projects.state", { project: into.value });
    sources = rows.map((x) => [x.source, `${x.name} (${app.t(x.decides ? "start.decides.yes" : "start.decides.no")})`]);
    divided.clear();
    parts.replaceChildren();
    maps = Object.fromEntries(["documents", "evidence"].map((space) => [space, select([["", app.t("start.import.nowhere")], ...sources], "", { on: { change: again } })]));
    spaces.replaceChildren(field(app.t("start.import.documents"), maps.documents), field(app.t("start.import.evidence"), maps.evidence));
    ready = made;
    again();
  };
  // One line for each folder with which paths of the earlier audit begin. A source can hold them under a folder of its own.
  const divide = (names) => {
    parts.replaceChildren(...(names.length ? [muted(app.t("start.import.divided"))] : []), ...names.map((name) => {
      const now = divided.get(name) ?? "", node = select([["", app.t("start.import.above")], ...sources, ...(now && !sources.some(([x]) => x === now) ? [[now, now]] : [])], now, { on: { change: () => { if (node.value) divided.set(name, node.value); else divided.delete(name); again(); } } });
      return field(app.t("start.import.begins", { folder: `\u2068${plain(name)}\u2069` }), node);
    }));
  };
  const given = () => ({ project: into.value, archive: archive.value(), ...(divided.size ? { maps: [...divided].map(([name, source]) => ({ name, source })) } : {}), ...Object.fromEntries(Object.entries(maps).filter(([, x]) => x.value).map(([k, x]) => [k, x.value])), ...(name.value.trim() ? { name: name.value.trim() } : {}), ...(keep.checked ? { keep: true } : {}) });
  const exchanged = (r) => r.archive === "export"; // The history of this project from another computer, and no audit of somebody else.
  const show = (r, known) => exchanged(r) ? [text(app.t("start.import.exchange")), el("dl", { class: "numbers" }, [["claims", "claim"], ["findings", "finding"]].map(([k, name]) => el("div", {}, el("dt", {}, app.t(`start.import.${k}`)), el("dd", {}, app.number(r.unique[name] ?? 0)))))] : [el("dl", { class: "numbers" }, ["claims", "findings", "withdrawn", "documents", "groups"].filter((k) => k in r.unique).map((k) => el("div", {}, el("dt", {}, app.t(`start.import.${k === "documents" ? "pages" : k}`)), el("dd", {}, app.number(r.unique[k]))))),
    muted(app.t("start.import.trust")), Object.keys(r.not_repeated ?? {}).length ? state("warn", app.t("start.import.gaps")) : null, r.notes?.length ? el("div", {}, muted(app.t("start.import.notes")), el("ul", {}, r.notes.slice(0, 20).map((x) => el("li", {}, known(x) || el("bdi", { lang: "en" }, plain(x)))))) : null];
  // Whether the audit belongs to the chosen sources. A preview in which most of it was not found is no success.
  const fits = (r) => {
    const { fit } = r, t = app.t;
    if (!fit) return [];
    if (!fit.captured) return [state("warn", t("start.fit.never")), text(t("start.fit.never.about"))];
    const { found, evidence, statements, warning, proposal, examples } = fit, places = Object.values(evidence).reduce((x, y) => x + y, 0), first = warning && examples[warning]?.[0];
    const share = (part, whole) => t("start.fit.share", { part: app.number(part), whole: app.number(whole) });
    const names = [...new Set([...fit.folders.map((x) => x.folder), ...Object.keys(proposal?.all ?? {}).filter((x) => x.endsWith("/")), ...divided.keys()])].sort();
    divide(names.length > 1 || divided.size ? names : []);
    if (warning) more.open = true;
    const use = () => {
      divided.clear();
      for (const [name, source] of Object.entries(proposal.all)) if (!maps[name]) divided.set(name, source); else maps[name].value = source;
      for (const [name, node] of Object.entries(maps)) if (!(name in proposal.all)) node.value = "";
      divide(names);
      again();
      look.click();
    };
    return [state(!warning ? "ok" : proposal || warning !== "changed" ? "warn" : "off", t(warning ? "start.fit.few" : "start.fit.most")), el("dl", { class: "facts" }, [["found", statements], ...["changed", "absent", "unmapped", "unread"].filter((k) => found[k]).map((k) => [k, 0])].map(([k, whole]) => el("div", {}, el("dt", {}, t(`start.fit.${k}`)), el("dd", {}, whole ? share(found[k], whole) : app.number(found[k])))),
      places ? el("div", {}, el("dt", {}, t("start.fit.evidence")), el("dd", {}, share(evidence.found, places))) : null),
    warning && !proposal ? text(t(`start.fit.why.${warning}`)) : null, first ? el("p", { class: "muted" }, t("start.fit.example"), " ", where(first.path)) : null,
    proposal ? el("div", { class: "card start-better" }, head(t("start.fit.better")), el("ul", {}, Object.entries(proposal.all).map(([name, source]) => el("li", {}, name === "documents" || name === "evidence" ? t(`start.import.${name}`) : el("bdi", { dir: "ltr" }, plain(name)), ": ", el("strong", {}, el("bdi", {}, sources.find(([id]) => id === source)?.[1] ?? source))))), text(t("start.fit.then", { share: share(proposal.found.found, statements) })), row(primary(t("start.fit.use"), use))) : null];
  };
  const attempt = (action, act) => app.attempt(async () => {
    if (!archive.value()) { alert.replaceChildren(state("error", app.t("start.import.missing"))); return; }
    alert.replaceChildren(); told.replaceChildren();
    try { const r = (await app.start(action, given(), { title: app.t(action === "import.try" ? "start.import.trying" : "start.import.running") })).outcome.result; const known = await app.known(r.notes ?? []).catch(() => () => ""); act([...(r.moved ? [state("off", app.t("start.import.moved", { count: app.number(r.moved) })), muted(app.t("start.import.moved.about"))] : []), ...fits(r), ...show(r, known)].filter(Boolean), r); } catch (problem) { alert.replaceChildren(state("error", app.t(action === "import.try" ? "start.import.refused" : "start.import.failed")), reason(problem.message)); }
  });
  const run = primary(app.t("start.import.run"), attempt("import.run", (rows, r) => { told.replaceChildren(card(state("ok", app.t(r.already_imported ? "start.import.before" : exchanged(r) ? "start.import.exchange.done" : "start.import.done")), ...rows)); buttons.replaceChildren(...(exchanged(r) ? [] : [button(app.t("earlier.show"), () => app.go(`/project/${into.value}/earlier`))]), primary(app.t("start.done.overview"), () => app.go(`/project/${into.value}`))); }));
  const look = primary(app.t("start.import.look"), attempt("import.try", (rows, r) => {
    const doubt = r.fit?.captured && r.fit.warning && (r.fit.proposal || r.fit.warning !== "changed"); // If only the sentences changed, the sources can well be the right ones.
    const early = r.fit && !r.fit.captured; // Nobody can tell whether it fits, so this is no reason to go on.
    told.replaceChildren(card(head(app.t("start.import.would")), muted(app.t(doubt ? "start.import.doubt" : early ? "start.import.early" : "start.import.unwritten")), ...rows));
    if (r.fit?.warning) told.scrollIntoView({ block: "start" }); // The choices above it opened and moved it away.
    buttons.replaceChildren(cancel, look2, doubt || early ? anyway : run); // Whoever goes on although most of it was not found does it knowingly.
  }));
  const anyway = button(app.t("start.import.anyway"), () => run.click());
  const look2 = button(app.t("start.import.look"), () => { again(); look.click(); }), cancel = button(app.t("start.cancel"), () => app.go("/")), buttons = foot(cancel, look);
  into.addEventListener("change", draw);
  for (const x of [name, keep]) x.addEventListener("input", again);
  await draw();
  more.append(el("summary", {}, app.t("start.import.more")), muted(app.t("start.import.map")), spaces, parts, field(app.t("start.import.name"), name, app.t("start.import.named")), el("label", { class: "choice" }, keep, app.t("start.import.keep")));
  put(root, field(app.t("start.import.into"), into), archive.node, more, alert, told, buttons);
}

async function example(root, app) {
  const name = input(app.t("start.example.name"), { dir: "auto", maxlength: "120" }), alert = said(), made = el("p");
  const place = chooser(app, app.t("start.place.where"), (await app.ask("folders.results")).place, { show: "folders", near: true, changed: () => draw() }), copied = clouded(app);
  const draw = () => { copied.look(place.value()); made.replaceChildren(app.t("start.place.made"), " ", where(inside(place.value(), name.value.trim()))); };
  const act = async () => {
    const given = { place: place.value(), name: name.value, example: true };
    if (!await fits(app, alert, given)) return;
    const { result } = await app.start("projects.new", given, { title: app.t("start.making") });
    done = { id: result.id, folder: result.folder };
    await first(app);
  };
  name.addEventListener("input", draw);
  draw();
  put(root, title(app.t("start.example")), text(app.t("start.example.text")), muted(app.t("start.example.safe")), field(app.t("start.place.name"), name), place.node, copied.node, made, alert, foot(button(app.t("start.cancel"), () => app.go("/")), primary(app.t("start.example.go"), app.attempt(act))));
}

// The styles of this area hold only below its own class.
const own = (show) => (root, ...given) => { root.classList.add("start"); return show(root, ...given); };
export const pages = [
  { path: "/", title: "start.projects", show: own(projects) },
  { path: "/new", title: "start.new", show: own(steps) },
  { path: "/open", title: "start.open", hidden: true, show: own(open) },
  { path: "/folders", title: "start.folders", hidden: true, show: own(folders) },
  { path: "/import", title: "start.import", hidden: true, show: own(earlier) },
  { path: "/example", title: "start.example", hidden: true, show: own(example) },
];
