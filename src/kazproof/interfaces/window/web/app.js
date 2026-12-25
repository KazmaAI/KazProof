// The frame of the window: calls, texts, pages. It knows nothing about verdicts.
import { spent } from "./enter.js";
import * as parts from "./parts.js";
import { ICONS } from "./icons.js";
import { pick } from "./picker.js";
import { pages as start } from "./pages/start.js";
import { pages as needs } from "./pages/needs.js";
import { pages as review } from "./pages/review.js";
import { pages as earlier } from "./pages/earlier.js";
import { pages as correct } from "./pages/correct.js";
import { pages as approve } from "./pages/approve.js";
import { pages as reports } from "./pages/reports.js";
import { pages as results } from "./pages/results.js";
import { pages as windows } from "./pages/windows.js";
import { pages as agents } from "./pages/agents.js";
import { pages as judge } from "./pages/judge.js";
import { pages as help } from "./pages/help.js";

const { el } = parts;
const PAGES = [...start, ...agents, ...results, ...judge, ...review, ...earlier, ...correct, ...approve, ...reports, ...needs, ...windows, ...help];
const REVIEW = "/project/:project/review"; // its place in the list shows how much waits
const CARE = "/project/:project/care"; // helps when the stored data of a project cannot be read
const DRAWN = { "/": "home", "/new": "plus", "/open": "folder", "/needs": "needs", "/help": "help", "/project/:project": "overview", "/project/:project/documents": "files", [REVIEW]: "review", "/project/:project/correct": "correct",
  "/project/:project/approve": "approve", "/project/:project/care": "care", "/project/:project/reports": "report", "/project/:project/settings": "settings" };
const NAME = "KazProof", START = "kazproof app"; // the same in every language
const BEAT = 20000, FIRST = 150, SLOWEST = 1000; // milliseconds until the page asks again: without work, at the begin of work, and later
const at = (id) => document.getElementById(id);
const given = new URLSearchParams(location.hash.slice(1));
if (given.get("key")) {
  for (const name of ["key", "look", "language"]) if (given.get(name)) sessionStorage.setItem(name, given.get(name));
  history.replaceState(null, "", `/#${given.get("page") || "/"}`);
}
let key = sessionStorage.getItem("key") || "", trusted = false, over = false;
const texts = {};
let shown = 0;

export class Failure extends Error { constructor(message, code, kind = "") { super(message); this.code = code; this.kind = kind; } }

// Calls ---------------------------------------------------------------------------------------------
// Other tabs of the same window: they give the key to a new tab, and they hear that the person quit.
const wire = new BroadcastChannel("kazproof");
let wanted = null;
wire.onmessage = ({ data }) => {
  if (data.ask && trusted && !over) wire.postMessage({ key });
  else if (data.key) wanted?.(data.key);
  else if (data.quit) ended();
};
const shared = () => new Promise((done) => {
  const wait = setTimeout(() => { wanted = null; done(false); }, 400);
  wanted = (found) => { wanted = null; clearTimeout(wait); const other = found !== key; key = found; sessionStorage.setItem("key", key); done(other); };
  wire.postMessage({ ask: "key" });
});

async function send(method, path, body, heads = {}) {
  const ask = () => fetch(path, { method, headers: { "X-KazProof-Key": key, ...heads }, body: body === undefined ? undefined : JSON.stringify(body) });
  let answer;
  try {
    if (!key) await shared();
    answer = await ask();
    if (answer.status === 403 && await shared()) answer = await ask();
    for (let n = 0; answer.status === 503 && n < 5; n++) { await new Promise((r) => setTimeout(r, 500)); answer = await ask(); }
  } catch { missing("app.gone"); throw new Failure(app.t("app.gone"), 2, "gone"); }
  if (answer.status === 403) { const why = spent && !key ? "app.once" : "app.earlier"; missing(why); throw new Failure(app.t(why), 2, "earlier"); }
  trusted = true;
  missing("");
  return answer;
}
async function call(method, path, body, heads) {
  const told = await (await send(method, path, body, heads)).json();
  parts.learn(told.words);
  if (!told.ok) throw new Failure(told.error, told.code);
  return told;
}
// One line above everything as long as nobody answers.
function missing(name) {
  const line = at("gone");
  if (over || !line || (line.dataset.name ?? "") === name) return;
  line.dataset.name = name;
  line.replaceChildren(...(name ? [parts.state("error", app.t(name)), parts.code(START), parts.button(app.t("app.again"), app.attempt(async () => { await beat(); show(); }), { class: "small" })] : []));
}

export const app = {
  parts, pages: PAGES, project: "", person: "", language: "en", look: "system", projects: [],
  t(name, values = {}) {
    const found = texts[app.language]?.[name] ?? texts.en?.[name];
    if (found === undefined) { console.error(`no text ${name}`); return name; }
    return found.replace(/\{(\w+)\}/g, (_, k) => apart(values[k] ?? `{${k}}`));
  },
  // Every page of a project needs its project file. If that cannot be read, nothing is wrong with the stored data, and only its text helps. Nothing if the file is all right.
  async damaged(file = null) {
    file ??= app.project ? await app.ask("settings.look", { project: app.project }).catch(() => null) : null;
    return file?.problem ? el("section", { class: "card" }, el("p", {}, parts.state("error", app.t("reports.set.damaged"))), parts.program(file.problem), el("p", { class: "muted" }, app.t("reports.set.damaged.next")), parts.row(parts.primary(app.t("reports.set.damaged.go"), () => app.go(`/project/${app.project}/settings/text`)))) : null;
  },
  async ask(name, body = {}) { const told = await call("POST", `/api/ask/${name}`, body); return told.outcome ?? told.result; },
  // Sentences and values of the program itself are English. This gives the words of the window for those that have some, and nothing for the others.
  async known(values) {
    const wanted = [...new Set(values.filter(Boolean))].slice(0, 500);
    if (app.language !== "ar" || !wanted.length) return () => "";
    const { found } = await app.ask("core.arabic", { texts: wanted });
    return (value) => parts.renamed(found[value] ?? "");
  },
  // How the sources of a project are called on the pages. See `sources` in parts.js.
  async names(project) { parts.sources(project ? (await app.ask("projects.names", { project }).catch(() => ({}))).names : {}); },
  // Long work: a box with time, last step and a way to stop. Resolves with the finished job. It goes on if the person opens another page or loads this one again.
  async start(name, body = {}, { title = app.t("app.working"), quiet = false } = {}) {
    const { job } = await call("POST", `/api/start/${name}`, body, { "X-KazProof-Title": encodeURIComponent(title), "X-KazProof-Place": encodeURIComponent(location.hash.slice(1) || "/") });
    if (!quiet) mine([...mine(), job]);
    return new Promise((resolve, reject) => { work.set(job, { told: { id: job, label: title, state: "waiting", seconds: 0, steps: 0, last: "" }, quiet, resolve, reject }); draw(); soon(FIRST); });
  },
  async file(token) { const answer = await send("GET", `/api/files/${token}`); if (!answer.ok) { const told = await answer.json(); parts.learn(told.words); throw new Failure(told.error, 2); } return answer.blob(); },
  // Gives a file that an action made to the person, under this name.
  async save(token, name) {
    const place = URL.createObjectURL(await app.file(token)), way = el("a", { href: place, download: name });
    document.body.append(way);
    way.click();
    way.remove();
    setTimeout(() => URL.revokeObjectURL(place), 60000);
    app.say(app.t("app.saved", { name }));
  },
  // A report inside of the page. It runs no script and reaches nobody.
  async view(token, title) { const { address } = await call("POST", `/api/files/${token}/show`); return el("iframe", { class: "view", src: address, title }); },
  // Opens the overview and begins the check there, for a button of another page. The address alone never begins anything.
  check() { app.begin = app.project; app.go(`/project/${app.project}`); },
  go(path) { if (location.hash === `#${path}`) show(); else location.hash = path; },
  // A note at the lower edge. A good one leaves by itself, a failure stays until it is closed. Whoever had the time to read it and opens another page takes it away.
  say(message, tone = "ok") {
    message = parts.sentence(message);
    const close = () => note.remove();
    const note = el("div", { class: "note", data: { tone } }, parts.state(tone, message), parts.link(app.t("app.close"), close));
    at("said").replaceChildren(note);
    read = Date.now() + (tone === "ok" ? 1500 : 5000);
    tell(message, tone === "error" ? "alarm" : "told");
    if (tone !== "ok") return;
    let wait = setTimeout(close, 10000);
    for (const event of ["pointerenter", "focusin"]) note.addEventListener(event, () => clearTimeout(wait));
    for (const event of ["pointerleave", "focusout"]) note.addEventListener(event, () => { clearTimeout(wait); wait = setTimeout(close, 5000); });
  },
  // A folder or file of this computer, chosen in a dialog. See picker.js.
  pick: (given) => pick(app, given),
  // Runs what a button does. A failure is shown as a sentence and never lost.
  attempt: (act) => async (event) => {
    const from = event?.currentTarget?.tagName === "BUTTON" ? event.currentTarget : null, had = from === document.activeElement;
    if (from) from.disabled = true;
    try { await act(event); } catch (problem) { console.warn(problem); app.say(parts.sentence(problem.message), "error"); }
    finally { if (from) { from.disabled = false; if (had && from.isConnected && parts.lost()) from.focus({ preventScroll: true }); } }
  },
  async settings(changed) { Object.assign(app, await app.ask("person.set", changed)); for (const name of ["look", "language"]) sessionStorage.setItem(name, app[name]); await dress(); await show(true); },
  async quit() {
    const { jobs } = await call("GET", "/api/jobs"), running = jobs.filter(active);
    const bodies = running.length ? [parts.state("warn", app.t("app.quit.running")), el("ul", {}, running.map((x) => el("li", {}, x.label || x.title))), app.t("app.quit.kept")] : [app.t("app.quit.about")];
    if (!await parts.confirm(app.t("app.quit.ask"), bodies, app.t("app.quit"), app.t("app.quit.stay"), { danger: running.length > 0 })) return;
    await call("POST", "/api/quit", { anyway: true });
    wire.postMessage({ quit: true });
    ended();
  },

  // Numbers and times, always with the digits 0 to 9 and in the time zone of the person.
  number: (value, how = {}) => new Intl.NumberFormat(tongue(), how).format(value),
  size(bytes) { let step = 0; while (bytes >= 1000 && step < 3) { bytes /= 1000; step++; } return app.number(bytes, { style: "unit", unit: ["byte", "kilobyte", "megabyte", "gigabyte"][step], unitDisplay: step ? "short" : "long", maximumFractionDigits: bytes < 10 && step ? 1 : 0 }); },
  lasting(seconds) {
    const all = Math.round(seconds), some = [[Math.floor(all / 3600), "hour"], [Math.floor(all / 60) % 60, "minute"], [all % 60, "second"]].filter(([n], at_) => n || (at_ === 2 && all < 60));
    return some.slice(0, 2).map(([n, unit]) => app.number(n, { style: "unit", unit, unitDisplay: "short" })).join(" ");
  },
  // 2026-12-24 17:05, as the reports have it. `day` leaves the time out.
  date(value, day = false) {
    return apart(stamp(new Date(value), day));
  },
  // An element with the time in short. The exact time stands in its title. `how` is "time", "day" or "ago".
  time(value, how = "time") {
    const moment = new Date(value);
    if (Number.isNaN(moment.getTime())) return el("span", {}, String(value));
    const exact = `${new Intl.DateTimeFormat(tongue(), { dateStyle: "full", timeStyle: "long" }).format(moment)} (${moment.toISOString().replace(/\.\d+Z$/, "Z")})`;
    return el("time", { datetime: moment.toISOString(), title: exact, dir: how === "ago" ? null : "ltr" }, how === "ago" ? ago(moment) : stamp(moment, how === "day"));
  },
};
const two = (n) => String(n).padStart(2, "0");
const stamp = (moment, day) => `${moment.getFullYear()}-${two(moment.getMonth() + 1)}-${two(moment.getDate())}${day ? "" : ` ${two(moment.getHours())}:${two(moment.getMinutes())}`}`;
// Behind an Arabic word 2099-01-01 would read 01-01-2099. So a value that begins with a digit and is more than one number keeps its own direction.
const apart = (value) => (app.language === "ar" && /^\d[\d.,]*[^\d.,]/.test(value) && !/[\u0600-\u06ff]/.test(value) ? `\u2066${value}\u2069` : value);
const tongue = () => (app.language === "ar" ? "ar-u-nu-latn-ca-gregory" : "en-GB");
function ago(moment) {
  const seconds = (moment - Date.now()) / 1000, told = new Intl.RelativeTimeFormat(tongue(), { numeric: "auto" });
  for (const [unit, size] of [["year", 31557600], ["month", 2629800], ["day", 86400], ["hour", 3600], ["minute", 60]]) if (Math.abs(seconds) >= size) return told.format(Math.trunc(seconds / size), unit);
  return told.format(0, "minute");
}
// For screen readers only. The text goes away again, so that nobody finds it twice while reading.
let quietly;
function tell(message, where = "told") {
  const places = [at("told"), at("alarm")], place = at(where);
  if (!place) return;
  place.textContent = "";
  setTimeout(() => { place.textContent = message; }, 50);
  clearTimeout(quietly);
  quietly = setTimeout(() => { for (const x of places) x.textContent = ""; }, 8000);
}
Object.assign(parts.words, { t: (name, values) => app.t(name, values), number: (value) => app.number(value), tell });

// Work ------------------------------------------------------------------------------------------------
const work = new Map(); // what runs, also what another tab began or this one before it was loaded again
const active = (x) => x.state === "waiting" || x.state === "running";
const mine = (all) => { if (all) sessionStorage.setItem("jobs", JSON.stringify(all)); return JSON.parse(sessionStorage.getItem("jobs") || "[]"); };
let pause = BEAT, timer, asking = null;
function soon(wait) { pause = wait; clearTimeout(timer); if (!over) timer = setTimeout(() => beat().catch(() => {}), pause); }
// Says that this page is still open, and asks for all work at once.
const beat = () => (asking ??= look().finally(() => { asking = null; soon(work.size ? (pause >= BEAT ? FIRST : Math.min(Math.max(pause, FIRST) * 1.5, SLOWEST)) : BEAT); }));
async function look() {
  const before = new Set(work.keys()); // What begins while this question is under way may not stand in its answer yet.
  let jobs;
  try { ({ jobs } = await call("GET", "/api/jobs")); }
  catch (problem) {
    if (problem.kind) for (const [id, x] of [...work]) if (x.reject) { work.delete(id); x.reject(problem); } else work.delete(id);
    draw();
    throw problem;
  }
  const known = new Map(jobs.map((x) => [x.id, x]));
  for (const x of jobs) if (active(x) && !work.has(x.id)) work.set(x.id, { told: x });
  for (const id of mine()) if (!work.has(id)) { const told = known.get(id); if (told && !active(told)) work.set(id, { told }); else if (!told) mine(mine().filter((x) => x !== id)); }
  let ended_ = false;
  for (const [id, x] of [...work]) {
    if (!known.has(id) && !before.has(id)) continue;
    x.told = known.get(id) ?? { ...x.told, state: "failed", error: app.t("app.lost"), code: 2 };
    if (active(x.told)) continue;
    work.delete(id);
    ended_ = true;
    const own = mine().includes(id);
    if (own) mine(mine().filter((y) => y !== id));
    if (x.resolve) {
      if (x.told.state === "done") call("GET", `/api/jobs/${id}`).then(x.resolve, x.reject);
      else x.reject(new Failure(x.told.error, x.told.code, x.told.state));
    } else if (own) finished(x.told); // It ended while this page was loaded again. Nobody waits for the answer any more.
  }
  draw();
  if (ended_) waits(true);
}
function finished(told) {
  const good = told.state === "done", name = told.label || told.title;
  app.say(good ? app.t("app.ended", { name }) : `${name}: ${parts.sentence(told.error)}`, good ? "ok" : told.state === "stopped" ? "warn" : "error");
  if (good && told.place.startsWith("/")) at("said").firstChild.lastChild.before(parts.link(app.t("app.show"), () => { at("said").replaceChildren(); app.go(told.place); }));
}
// The boxes of what runs. They are kept while they change, so that the button to stop stays under the finger.
function draw() {
  const list = at("work"), all = [...work].filter(([, x]) => !x.quiet);
  for (const box of [...list.children]) if (!all.some(([id]) => box.dataset.job === id)) box.remove();
  for (const [id, x] of all) {
    let box = [...list.children].find((y) => y.dataset.job === id);
    if (!box) {
      const stop = parts.button(app.t("app.stop"), app.attempt(async () => { x.stopping = true; draw(); await call("POST", `/api/jobs/${id}/stop`); soon(FIRST); }));
      box = el("section", { class: "working", data: { job: id }, "aria-label": x.told.label || x.told.title }, el("h2", {}, x.told.label || x.told.title), el("div", { class: "bar", "aria-hidden": "true" }), el("progress", { hidden: true }), el("p"), el("p", { class: "muted" }), stop);
      list.append(box);
      tell(x.told.label || x.told.title);
    }
    const [, bar, share, time, last, stop] = box.children, told = x.told, stopping = told.stopping || x.stopping;
    const some = told.whole > 0 && told.done !== null;
    bar.hidden = some || told.state === "waiting";
    share.hidden = !some;
    box.classList.toggle("waits", told.state === "waiting");
    if (some) { share.max = told.whole; share.value = told.done; }
    time.textContent = stopping ? app.t("app.stopping") : told.state === "waiting" ? app.t("app.waiting") : [app.t("app.since", { time: app.lasting(told.seconds) }), some ? app.t("app.share", { done: app.number(told.done), whole: app.number(told.whole) }) : told.steps ? app.t("app.stored", { steps: app.number(told.steps) }) : ""].filter(Boolean).join(" · ");
    last.textContent = told.last ? app.t(told.steps && !told.now ? "app.laststep" : "app.now", { step: parts.sentence(told.last) }) : told.seconds > 20 ? app.t("app.goon") : "";
    stop.disabled = Boolean(stopping);
  }
}
function ended() {
  over = true;
  clearTimeout(timer);
  sessionStorage.removeItem("key");
  document.title = app.t("app.over");
  document.body.replaceChildren(el("main", { class: "over" }, el("img", { src: "/mark.svg", alt: "", width: 56, height: 56 }), el("h1", { tabindex: "-1" }, app.t("app.over")), el("p", {}, app.t("app.over.kept")), el("p", { class: "muted" }, app.t("app.over.again")), parts.code(START)));
  document.querySelector("h1").focus();
}

// The frame -------------------------------------------------------------------------------------------
async function dress() {
  app.language ||= document.documentElement.lang || "en";
  document.documentElement.lang = app.language;
  document.documentElement.dir = app.language === "ar" ? "rtl" : "ltr";
  document.documentElement.dataset.look = app.look;
  await Promise.all([...new Set(["en", app.language])].map(async (x) => { texts[x] ??= await (globalThis.early?.[x] ?? fetch(`/texts/${x}.json`).then((y) => y.json())); }));
  at("skip").textContent = app.t("app.skip");
}

const waiting = { project: "", number: null, at: 0, slow: false };
// How much waits for a person, beside the place where it is decided. It is asked beside the page and seldom, and not again for a large project until work has changed something.
async function waits(anew = false) {
  if (!app.project || !PAGES.some((p) => p.path === REVIEW)) return;
  const other = waiting.project !== app.project, age = Date.now() - waiting.at;
  if (other) Object.assign(waiting, { project: app.project, number: null });
  if (!other && !anew && (waiting.slow || age < 30000)) return;
  const project = app.project, began = waiting.at = Date.now();
  let number = null;
  try { ({ waiting: number } = await app.ask("core.waiting", { project })); } catch { /* A project that was never checked has no number. */ }
  if (project !== app.project) return;
  Object.assign(waiting, { number, slow: Date.now() - began > 1500 });
  badge();
}
function badge() {
  const place = document.querySelector("#side a[data-review]");
  place?.querySelector(".count")?.remove();
  if (place && waiting.project === app.project && waiting.number) place.append(el("span", { class: "count" }, el("span", { "aria-hidden": "true" }, app.number(waiting.number)), parts.unseen(` ${app.t("app.count", { count: app.number(waiting.number) })}`)));
}

function frame(path) {
  const had = document.activeElement?.id, menu = at("side").dataset.open, opened = document.querySelector("header .panel:not([hidden])")?.previousSibling.id;
  const project = app.projects.find((x) => x.id === app.project);
  const others = app.projects.filter((x) => x.id !== app.project).slice(0, 8);
  const change = parts.drop([parts.icon("folder"), el("span", { dir: "auto" }, project?.name ?? "")], (close) => [
    el("p", { class: "muted", dir: "ltr" }, project?.path ?? ""),
    others.length ? el("h2", {}, app.t("app.otherprojects")) : null,
    ...others.map((x) => el("a", { href: `#/project/${x.id}`, on: { click: close } }, el("span", { dir: "auto" }, x.name), el("span", { class: "muted", dir: "ltr" }, x.path))),
    el("a", { href: "#/", on: { click: close } }, app.t("app.allprojects")),
  ], { id: "projects", title: app.t("app.changeproject") });
  const own = parts.drop([parts.icon("language"), el("span", {}, app.t("app.settings"))], () => {
    const person = parts.input(app.person, { id: "person", dir: "auto", autocomplete: "name", maxlength: 200, on: { change: app.attempt(async () => { Object.assign(app, await app.ask("person.set", { person: person.value.trim() }), { language: app.language }); app.say(app.t(typed ? "app.person.typed" : "app.person.saved")); if (typed) named(); else await show(true); }) } }); // The page names who acts. Words that somebody typed there would be lost with it.
    return [
      parts.field(app.t("app.language"), parts.select([["en", "English"], ["ar", "العربية"]], app.language, { id: "language", on: { change: app.attempt((e) => app.settings({ language: e.target.value })) } })),
      parts.field(app.t("app.look"), parts.select(["system", "dark", "light"].map((x) => [x, app.t(`app.look.${x}`)]), app.look, { id: "look", on: { change: app.attempt((e) => app.settings({ look: e.target.value })) } })),
      parts.field(app.t("app.person"), person, app.t("app.person.about")),
    ];
  }, { id: "own", end: true });
  const places = parts.button([parts.icon("menu"), el("span", {}, app.t("app.menu"))], () => open(!at("side").dataset.open), { id: "menu", "aria-controls": "side", "aria-expanded": String(Boolean(menu)) });
  at("top").replaceChildren(places, el("a", { href: "#/", class: "brand" }, el("img", { src: "/mark.svg", alt: "", width: 28, height: 28 }), el("span", {}, NAME)), project ? change : "", el("span", { class: "gap" }), own);

  const one = (p) => {
    const to = p.path.replace(":project", app.project), here = path === to || (p.path !== "/" && path.startsWith(`${to}/`) && !PAGES.some((q) => !q.hidden && q !== p && q.path.length > p.path.length && within(path, q)));
    return el("li", {}, el("a", { href: `#${to}`, "aria-current": here ? "page" : undefined, data: p.path === REVIEW ? { review: "" } : {}, on: { click: () => open(false) } }, parts.icon(p.icon in ICONS ? p.icon : DRAWN[p.path] ?? "place"), el("span", {}, app.t(p.title))));
  };
  const seen = PAGES.filter((p) => !p.hidden), first = seen.findIndex((p) => p.project), general = seen.filter((p) => !p.project);
  const before = general.filter((p) => first < 0 ? start.includes(p) : seen.indexOf(p) < first), after = general.filter((p) => !before.includes(p));
  const side = at("side");
  side.setAttribute("aria-label", app.t("app.places"));
  side.replaceChildren(el("ul", {}, before.map(one)),
    ...(app.project ? [el("h2", {}, el("bdi", {}, project?.name ?? app.t("app.project"))), el("ul", {}, seen.filter((p) => p.project).map(one))] : []),
    el("ul", { class: "end" }, after.map(one), el("li", {}, parts.button([parts.icon("quit"), el("span", {}, app.t("app.quit"))], app.attempt(() => app.quit()), { id: "quit" }))));
  badge();
  if (opened) at(opened)?.parentNode.show(true, false);
  if (had && at(had) !== document.activeElement) at(had)?.focus();
}
const within = (path, page) => { const to = page.path.replace(":project", app.project); return path === to || path.startsWith(`${to}/`); };
// On a narrow window the list of places opens below the head.
function open(yes) {
  if (yes) at("side").dataset.open = "yes"; else delete at("side").dataset.open;
  at("menu").setAttribute("aria-expanded", String(yes));
}

// Pages -------------------------------------------------------------------------------------------------
const heights = new Map();
const named = () => { for (const x of at("page").querySelectorAll("[data-person]")) { x.textContent = app.t(x.dataset.person, { person: app.person }); x.hidden = !app.person; } };

let last = null, read = 0, typed = false; // typed: whether somebody has written something on this page
// The boxes at the lower edge cover nothing for good. The page and the buttons that stay at the edge get as much room below them as the boxes take.
const room = new ResizeObserver((all) => { for (const { target: x } of all) document.documentElement.style.setProperty(`--${x.id}`, x.offsetHeight ? `${x.offsetHeight + 24}px` : "0px"); });
for (const x of ["said", "work"]) room.observe(at(x));
async function show(stay = false, given) {
  const turn = ++shown, path = location.hash.slice(1) || "/", page = at("page");
  if (last !== null) heights.set(last, window.scrollY);
  const again = history.state?.entry; // The person went back to it.
  if (!again) history.replaceState({ entry: `${Date.now()}-${turn}` }, "");
  const same = last === history.state.entry;
  last = history.state.entry;
  document.body.dataset.entry = last; // The address changes a moment before its page is called for. Until both say the same, the page belongs to the former address.
  if (!stay && !same && Date.now() > read) at("said").replaceChildren();
  page.setAttribute("aria-busy", "true");
  typed = false;
  if (path !== `/project/${app.begin}`) app.begin = null; // Whoever went elsewhere at once finds no check that begins later.
  for (const x of page.children) x.inert = true; // Nobody presses a button of a page that is leaving.
  let found, unknown = false;
  try {
    const known = path.match(/^\/project\/([0-9a-f]+)(.*)$/);
    const listed = given ?? await app.ask("projects.list");
    if (turn !== shown) return;
    Object.assign(app, listed, { language: app.language });
    if (known) app.project = known[1];
    unknown = Boolean(app.project) && !app.projects.some((x) => x.id === app.project);
    if (unknown) { app.project = ""; unknown = Boolean(known); }
    sessionStorage.setItem("project", app.project);
    // The longest address that fits. `:project` stands for the open one, and the rest is handed over.
    found = unknown ? undefined : PAGES.map((p) => [p, p.path.replace(":project", app.project)]).filter(([, to]) => path === to || path.startsWith(to === "/" ? "//" : `${to}/`)).sort((a, b) => b[1].length - a[1].length)[0];
  } catch (problem) { found = [{ title: "app.failed", show() { throw problem; } }, path]; }
  if (turn !== shown) return;
  frame(path);
  // The former page stays until the new one is ready, so that nothing flickers. After a moment it makes room in any case.
  const old = [...page.children], root = el("div", { class: "content coming" });
  const arrive = () => { if (turn !== shown || !root.classList.contains("coming")) return; for (const x of old) x.remove(); root.classList.remove("coming"); if (!stay) window.scrollTo(0, (again && heights.get(last)) || 0); };
  page.prepend(root);
  const late = setTimeout(arrive, 200);
  document.title = `${app.t(found?.[0].title ?? "app.nopage")} · KazProof`;
  try {
    if (found?.[0].project) await app.names(app.project);
    if (turn !== shown) return;
    if (found) await found[0].show(root, app, path.slice(found[1].length + 1));
    else root.append(parts.title(app.t(unknown ? "app.noproject" : "app.nopage")), parts.text(app.t(unknown ? "app.noproject.about" : "app.nopage.about")), parts.row(parts.primary(app.t("app.home"), () => app.go("/"))));
  } catch (problem) {
    console.warn(problem);
    const file = path.startsWith("/project/") ? await app.damaged() : null;
    if (turn === shown) root.replaceChildren(...file ? [parts.title(app.t(found[0].title)), file] : [parts.title(app.t("app.failed")), parts.refusal(problem.message), el("p", { class: "muted" }, app.t(problem.code === 4 ? "app.defect" : "app.kept")), parts.row(parts.button(app.t("app.again"), () => show()), app.project && path.startsWith("/project/") && path !== CARE.replace(":project", app.project) ? parts.button(app.t("app.care"), () => app.go(CARE.replace(":project", app.project))) : null)]);
  }
  clearTimeout(late);
  if (turn !== shown) return;
  arrive();
  page.removeAttribute("aria-busy");
  if (document.body.dataset.ready && !stay && !same && !root.contains(document.activeElement) && !document.querySelector("dialog[open]")) {
    const heading = root.querySelector("h1") ?? page;
    heading.tabIndex = -1;
    heading.focus({ preventScroll: true });
  }
  document.body.dataset.ready = String(turn);
  if (!performance.getEntriesByName("shown").length) performance.mark("shown");
  waits();
}

history.scrollRestoration = "manual";
at("page").addEventListener("input", () => { typed = true; });
window.addEventListener("hashchange", () => (/^#(key|once)=/.test(location.hash) ? location.reload() : show())); // The address of a new start was pasted into this tab.
document.addEventListener("visibilitychange", () => { if (!document.hidden) soon(0); });
document.addEventListener("keydown", (event) => { if (event.key === "Escape" && at("side")?.dataset.open) { open(false); at("menu").focus(); } });
at("skip").addEventListener("click", (event) => { event.preventDefault(); at("page").focus(); }); // What follows # names a page of the window and no part of it.
app.project = sessionStorage.getItem("project") || "";
let begin;
try {
  app.language = document.documentElement.lang;
  await dress();
  Object.assign(app, begin = await app.ask("projects.list"));
  await dress();
} catch (problem) { console.warn(problem); }
await show(false, begin);
soon(0);
if (begin && !sessionStorage.getItem("unread")) app.ask("core.about").then((x) => { if (x.problem) { sessionStorage.setItem("unread", "told"); app.say(app.t("app.unread"), "warn"); } }, console.warn);
