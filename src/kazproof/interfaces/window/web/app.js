// The frame of the window: calls, texts, pages. It knows nothing about verdicts.
import * as parts from "./parts.js";
import { pick } from "./picker.js";
import { pages as start } from "./pages/start.js";
import { pages as needs } from "./pages/needs.js";
import { pages as review } from "./pages/review.js";
import { pages as correct } from "./pages/correct.js";
import { pages as approve } from "./pages/approve.js";
import { pages as reports } from "./pages/reports.js";
import { pages as results } from "./pages/results.js";
import { pages as windows } from "./pages/windows.js";

const { el } = parts;
const AREAS = ["app", "start", "needs", "results", "review", "correct", "approve", "reports", "windows"];
const PAGES = [...start, ...results, ...review, ...correct, ...approve, ...reports, ...needs, ...windows];
const given = new URLSearchParams(location.hash.slice(1));
if (given.get("key")) { sessionStorage.setItem("key", given.get("key")); history.replaceState(null, "", `/#${given.get("page") || "/"}`); }
const key = sessionStorage.getItem("key") || "";
const texts = {};
let shown = 0;

async function call(method, path, body) {
  let answer;
  try { answer = await fetch(path, { method, headers: { "X-KazProof-Key": key }, body: body === undefined ? undefined : JSON.stringify(body) }); }
  catch { throw new Failure(app.t("app.gone"), 2); }
  const told = await answer.json();
  if (!told.ok) throw new Failure(told.error, told.code);
  return told;
}
export class Failure extends Error { constructor(message, code) { super(message); this.code = code; } }

export const app = {
  parts, project: "", person: "", language: "en", look: "system", projects: [],
  t(name, values = {}) {
    const found = texts[app.language]?.[name] ?? texts.en?.[name];
    if (found === undefined) { console.error(`no text ${name}`); return name; }
    return found.replace(/\{(\w+)\}/g, (_, k) => values[k] ?? `{${k}}`);
  },
  number: (value) => new Intl.NumberFormat(app.language === "ar" ? "ar-u-nu-latn" : "en").format(value),
  async ask(name, body = {}) { const told = await call("POST", `/api/ask/${name}`, body); return told.outcome ?? told.result; },
  // Long work: a box with time, last step and a way to stop. Resolves with the finished job.
  async start(name, body = {}, { title = app.t("app.working"), quiet = false } = {}) {
    const { job } = await call("POST", `/api/start/${name}`, body);
    const last = el("p", { class: "muted" }), time = el("p", { class: "muted" });
    const stop = parts.button(app.t("app.stop"), async () => { stop.disabled = true; await call("POST", `/api/jobs/${job}/stop`); });
    const box = quiet ? null : el("div", { class: "working", role: "status" }, el("h2", {}, title), el("div", { class: "bar", "aria-hidden": "true" }), time, last, stop);
    if (box) document.body.append(box);
    try {
      for (let pause = 150; ; pause = Math.min(pause * 1.5, 1000)) {
        const told = await call("GET", `/api/jobs/${job}`);
        time.textContent = app.t("app.seconds", { seconds: app.number(Math.round(told.seconds)) });
        last.textContent = told.last ? app.t("app.laststep", { step: told.last }) : "";
        if (told.state === "done") return told;
        if (told.state === "failed" || told.state === "stopped") throw new Failure(told.error, told.code);
        await new Promise((r) => setTimeout(r, pause));
      }
    } finally { box?.remove(); }
  },
  async file(token) { const answer = await fetch(`/api/files/${token}`, { headers: { "X-KazProof-Key": key } }); if (!answer.ok) throw new Failure((await answer.json()).error, 2); return answer.blob(); },
  go(path) { if (location.hash === `#${path}`) show(); else location.hash = path; },
  say(message, tone = "ok") { document.getElementById("said").replaceChildren(el("div", { class: "note", data: { tone } }, parts.state(tone, message), parts.link(app.t("app.close"), () => document.getElementById("said").replaceChildren()))); },
  // A folder or file of this computer, chosen in a dialog. See picker.js.
  pick: (given) => pick(app, given),
  // Runs what a button does. A failure is shown as a sentence and never lost.
  attempt: (act) => async (event) => { const from = event?.currentTarget, held = from && document.activeElement === from; if (from) from.disabled = true; try { await act(event); } catch (problem) { console.warn(problem); app.say(problem.message, "error"); } finally { if (from) from.disabled = false; if (held && from.isConnected && document.activeElement === document.body) from.focus({ preventScroll: true }); } }, // A disabled button loses the keyboard, so it gets it back.
  async settings(changed) { Object.assign(app, await app.ask("person.set", changed)); await dress(); show(); },
};

async function dress() {
  app.language ||= navigator.language.startsWith("ar") ? "ar" : "en";
  document.documentElement.lang = app.language;
  document.documentElement.dir = app.language === "ar" ? "rtl" : "ltr";
  document.documentElement.dataset.look = app.look;
  for (const language of new Set(["en", app.language])) texts[language] ??= Object.assign({}, ...await Promise.all(AREAS.map(async (a) => (await fetch(`/texts/${a}.${language}.json`)).json())));
  document.getElementById("skip").textContent = app.t("app.skip");
}

function frame(path) {
  const top = document.getElementById("top"), side = document.getElementById("side");
  const language = parts.select([["en", "English"], ["ar", "العربية"]], app.language, { "aria-label": app.t("app.language"), on: { change: (e) => app.settings({ language: e.target.value }) } });
  const look = parts.select(["system", "dark", "light"].map((x) => [x, app.t(`app.look.${x}`)]), app.look, { "aria-label": app.t("app.look"), on: { change: (e) => app.settings({ look: e.target.value }) } });
  const project = app.projects.find((x) => x.id === app.project);
  top.replaceChildren(el("a", { href: "#/", class: "brand" }, el("img", { src: "/mark.svg", alt: "", width: 28, height: 28 }), "KazProof"), el("span", { class: "muted", dir: "auto" }, project?.name ?? ""), el("span", { class: "gap" }), language, look);
  const places = PAGES.filter((p) => !p.hidden && (!p.project || app.project));
  side.setAttribute("aria-label", app.t("app.places"));
  side.replaceChildren(...places.map((p) => { const to = p.path.replace(":project", app.project); return el("a", { href: `#${to}`, "aria-current": path === to || (p.path !== "/" && path.startsWith(`${to}/`)) ? "page" : undefined }, app.t(p.title)); }));
}

async function show() {
  const turn = ++shown;
  const path = location.hash.slice(1) || "/";
  const page = document.getElementById("page");
  const known = path.match(/^\/project\/([0-9a-f]+)(.*)$/);
  if (known) app.project = known[1];
  Object.assign(app, await app.ask("projects.list"), { language: app.language });
  // The longest address that fits. `:project` stands for the open one, and the rest is handed over.
  const found = PAGES.map((p) => [p, p.path.replace(":project", app.project)]).filter(([, to]) => path === to || path.startsWith(to === "/" ? "//" : `${to}/`)).sort((a, b) => b[1].length - a[1].length)[0];
  if (turn !== shown) return;
  frame(path);
  const root = el("div", { class: "content" });
  page.replaceChildren(root);
  document.title = `${app.t(found?.[0].title ?? "app.nopage")} · KazProof`;
  try {
    if (found) await found[0].show(root, app, path.slice(found[1].length + 1));
    else root.append(parts.title(app.t("app.nopage")), parts.link(app.t("app.home"), () => app.go("/")));
  }
  catch (problem) { console.warn(problem); if (turn === shown) root.replaceChildren(parts.title(app.t("app.failed")), parts.state("error", problem.message), parts.row(parts.button(app.t("app.again"), show))); }
  page.focus({ preventScroll: true });
  document.body.dataset.ready = String(turn);
}

window.addEventListener("hashchange", show);
try { Object.assign(app, await (async () => { const told = await call("POST", "/api/ask/projects.list", {}); return told.result; })()); await dress(); await show(); }
catch (problem) { await dress().catch(() => {}); document.getElementById("page").replaceChildren(el("div", { class: "content" }, parts.title(app.t("app.failed")), parts.state("error", problem.message))); }
