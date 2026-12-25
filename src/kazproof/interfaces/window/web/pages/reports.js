// Reports for people and programs. Whatever is made comes from the same command as in the terminal.
import { counts } from "../judged.js";
import { day, elsewhere, listed, pages as settings, program, tongue } from "./settings.js";

const PEOPLE = ["html", "dashboard", "pdf", "markdown"], TABLES = ["xlsx", "csv"], PROGRAMS = ["json", "jsonl", "sarif"];
const ENDINGS = { dashboard: ".html", markdown: ".md" };
const WITHOUT_LANGUAGE = ["csv", "json", "jsonl", "sarif"], AS_TEXT = ["md", "json", "jsonl", "csv", "sarif"];
const FILTERS = { severity: ["Critical", "High", "Medium", "Low"], owner: ["docs", "product", "publication", "translation", "policy", "unassigned"],
  status: ["open", "triaged", "proposed", "applied", "awaiting_verification", "closed", "accepted", "withdrawn", "deferred", "uncompared"],
  since: ["new", "reopened", "corrected", "closed", "withdrawn", "accepted", "passed"], question: ["behavior", "obligation", "publication", "measurement", "translation"] };
const LINES = 200, SIGNS = 60000; // of a preview as text
const wishes = new Map(); // what a person chose, by project, so that another language of the window loses nothing

// A frame without any right: no script, no form, no link out of it, no way to this page. It asks nobody for anything either, not even for a picture, and only the styles of the report itself get through.
async function framed(app, blob, label) {
  const policy = (await fetch("/mark.svg")).headers.get("Content-Security-Policy") ?? "";
  const word = policy.match(/'nonce-([\w-]+)'/)?.[1] ?? "";
  const rule = `<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'nonce-${word}'">`;
  const html = (await blob.text()).replace("<style>", `<style nonce="${word}">`).replace(/^(<!doctype html>)?/i, (start) => start + rule);
  const url = URL.createObjectURL(new Blob([html], { type: "text/html;charset=utf-8" }));
  return app.parts.el("iframe", { sandbox: "", src: url, title: label, class: "preview", referrerpolicy: "no-referrer" });
}

function cells(text) { // CSV as the program writes it: commas, and quotes that are doubled
  const rows = [[""]]; let quoted = false;
  for (let i = 0; i < text.length && rows.length <= 51; i++) {
    const c = text[i], row = rows[rows.length - 1];
    if (quoted) { if (c !== '"') row[row.length - 1] += c; else if (text[i + 1] === '"') { row[row.length - 1] += c; i++; } else quoted = false; }
    else if (c === '"') quoted = true; else if (c === ",") row.push(""); else if (c === "\n") rows.push([""]); else if (c !== "\r") row[row.length - 1] += c;
  }
  return rows.filter((r) => r.length > 1 || r[0]);
}

async function preview(app, file, label) {
  const { el, muted, table } = app.parts;
  const ending = file.name.split(".").pop(), blob = await app.file(file.token);
  if (ending === "html") return [await framed(app, blob, label), muted(app.t("reports.harmless"))];
  const text = (await blob.text()).replace(/^\ufeff/, "");
  if (ending === "csv") { const [head, ...rows] = cells(text); if (!rows.length) return [muted(app.t("reports.emptytable"))]; return [table(head, rows.slice(0, 50).map((r) => r.map((c) => el("span", { dir: "auto" }, c)))), rows.length >= 50 ? muted(app.t("reports.beginning")) : null]; }
  const some = text.split("\n").slice(0, LINES).join("\n").slice(0, SIGNS);
  return [el("pre", { class: "preview-text", tabindex: "0", dir: ending === "md" ? "auto" : "ltr", "aria-label": label }, some), some.length < text.length ? muted(app.t("reports.beginning")) : null];
}

function named(app, file) {
  const [, kind, language] = file.name.match(/^(brief|report|dashboard)\.(en|ar)\./) ?? [];
  if (kind) return app.t(`reports.file.${kind}`, { language: app.t(`reports.in.${language}`) });
  const stem = file.name.split(".")[0];
  return file.name.endsWith(".csv") ? app.t(`reports.table.${stem}`) : app.t("reports.file.data");
}

// What is not in the files. A person must not take a part for the whole.
function missing(app, about, made, wish) {
  const said = [], told = made.report.result, whole = made.kind === "dashboard" ? about : told;
  if (!about.complete || about.waiting) said.push(app.t(about.waiting ? "reports.left.waiting" : "reports.left.incomplete"));
  const unread = whole.not_read ?? {}, others = Object.entries(unread).filter(([k]) => k !== "withheld").reduce((n, [, x]) => n + x, 0);
  if (unread.withheld) said.push(app.t("reports.left.withheld"));
  if (others) said.push(app.t("reports.left.unread", { n: app.number(others) }));
  for (const [name, n] of Object.entries(told.left_out ?? {})) said.push(app.t(`reports.left.${name}`, { n: app.number(n) }));
  const readers = made.report.shown_to ?? [], closed = about.sources.filter((s) => s.readers.length);
  if (readers.length) said.push(app.t("reports.left.readers", { names: listed(app, readers) }));
  else if (wish.audience) said.push(app.t("reports.left.audience", { name: wish.audience }), ...(told.hidden?.length ? [app.t("reports.left.hidden", { list: listed(app, told.hidden.map((x) => app.t(`reports.detail.${x}`))) })] : []));
  else if (closed.length) said.push(app.t("reports.left.closed", { sources: listed(app, closed.map((s) => app.parts.source(s.name))), names: listed(app, [...new Set(closed.flatMap((s) => s.readers))]) }));
  if (made.kind === "sarif") said.push(app.t("reports.left.sarif"));
  if (["html", "pdf", "markdown"].includes(made.kind)) said.push(app.t("reports.left.twins"));
  said.push(app.t("reports.left.quotes"));
  return said;
}

async function result(root, app, about, made, wish) {
  const { el, head, link, muted, row, state, table } = app.parts;
  const place = el("div", { class: "shown" });
  let asked = 0; // Only the last choice is shown, whichever file arrives first.
  const show = (file) => app.attempt(async () => {
    const turn = ++asked, label = named(app, file), seen = (await preview(app, file, label)).filter(Boolean);
    const fresh = turn === asked;
    for (const old of fresh ? place.querySelectorAll("iframe") : seen.filter((x) => x.tagName === "IFRAME")) URL.revokeObjectURL(old.src);
    if (fresh) place.replaceChildren(el("h3", { tabindex: "-1" }, app.t("reports.previewof", { name: label })), ...seen);
  });
  const get = (file) => app.attempt(() => app.save(file.token, file.name));
  const open = (file) => app.attempt(async () => { const url = URL.createObjectURL(await app.file(file.token)); if (!window.open(url, "_blank")) app.say(app.t("reports.blocked"), "warn"); setTimeout(() => URL.revokeObjectURL(url), 600000); });
  const ending = (file) => file.name.split(".").pop();
  const about_ = (what, file) => ({ "aria-label": `${what}: ${named(app, file)}` });
  const order = ["findings", "statements", "evidence"], rank = (f) => (order.indexOf(f.name.split(".")[0]) + 4) % 4;
  const rows = [...made.files].sort((a, b) => rank(a) - rank(b)).map((f) => [named(app, f), el("code", { dir: "ltr" }, f.name), app.size(f.bytes), row(
    ending(f) === "html" || AS_TEXT.includes(ending(f)) ? link(app.t("reports.preview"), show(f), about_(app.t("reports.preview"), f)) : ending(f) === "pdf" ? link(app.t("reports.open"), open(f), about_(app.t("reports.open"), f)) : null,
    link(app.t("reports.download"), get(f), about_(app.t("reports.download"), f)))]);
  const title = el("h2", { tabindex: "-1", class: "ready" }, state("ok", app.t("reports.ready", { name: app.t(`reports.kind.${made.kind}`) })));
  root.replaceChildren(title,
    made.folder ? el("p", {}, app.t("reports.kept"), " ", el("code", { dir: "ltr" }, made.folder)) : "",
    table([app.t("reports.file"), app.t("reports.name"), app.t("reports.size"), app.t("reports.what")], rows),
    row(made.files.length > 1 ? app.parts.button(app.t("reports.zip"), get(made.whole)) : null, made.folder || wish.readers.length || wish.audience ? null : app.parts.button(app.t("reports.keep"), app.attempt(() => make(root, app, about, { ...wish, keep: true })))),
    made.folder || wish.readers.length || wish.audience ? "" : muted(app.t(made.kind === "dashboard" ? "reports.keep.dashboard" : "reports.keep.about")),
    made.kind === "xlsx" ? muted(app.t("reports.office")) : "",
    head(app.t("reports.left")), el("ul", { class: "left" }, missing(app, about, made, wish).map((x) => el("li", {}, x))), place);
  title.focus();
  const first = made.files.find((f) => ending(f) === "html" && f.name.includes(`.${app.language}.`)) ?? made.files.find((f) => ending(f) === "html");
  if (first) await show(first)();
}

async function make(root, app, about, wish) {
  const given = { project: app.project, kind: wish.kind, ...(wish.keep ? { keep: true } : {}) };
  if (!WITHOUT_LANGUAGE.includes(wish.kind)) given.languages = wish.language === "both" ? ["en", "ar"] : [wish.language];
  if (wish.readers.length) given.readers = wish.readers;
  if (wish.kind !== "dashboard") {
    for (const [name, values] of Object.entries(wish.only)) if (values.length) given[name] = values;
    for (const name of ["baseline", "compared", "audience"]) if (wish[name]) given[name] = wish[name];
  }
  root.querySelector(".refused")?.remove();
  let done;
  try { done = await app.start("reports.make", given, { title: app.t("reports.making") }); }
  catch (problem) {
    if (elsewhere(problem)) throw problem;
    const nofont = problem.message.startsWith("no font was found"); // Then no other choice helps, and the page with the needed parts says how to get one.
    const why = app.parts.el("div", { class: "refused", tabindex: "-1", role: "alert" }, app.parts.el("p", {}, app.parts.state("error", app.t(nofont ? "reports.nofont" : wish.keep ? "reports.failed.keep" : "reports.failed"))),
      nofont ? app.parts.row(app.parts.button(app.t("reports.nofont.go"), () => app.go("/needs/font"))) : null, program(app, problem.message));
    if (wish.keep) root.prepend(why); else root.replaceChildren(why); // A former result would look like the answer.
    why.focus();
    return;
  }
  await result(root, app, about, done.result, wish);
}

function checks(app, label, choices, chosen, given = {}) {
  const { el } = app.parts;
  return el("fieldset", { class: "checks", ...given }, el("legend", {}, label), choices.map(([key, name]) => el("label", {}, el("input", { type: "checkbox", value: key, checked: chosen.includes(key), on: { change: (e) => {
    const at = chosen.indexOf(key);
    if (e.target.checked && at < 0) chosen.push(key); else if (!e.target.checked && at >= 0) chosen.splice(at, 1);
  } } }), " ", el("span", { dir: "auto" }, name))));
}

function narrowed(app, about, wish) {
  const { el, field, muted, select } = app.parts;
  const only = (name, choices) => checks(app, app.t(`reports.only.${name}`), choices, wish.only[name] ??= []);
  const label = (s) => `${day(s.created_at)} · ${app.t(`reports.state.${s.label}`)} · ${s.id.split(":").pop().slice(0, 6)}`;
  const states = about.states.filter((s) => !s.withheld).map((s) => [s.id, label(s)]);
  const chooser = (name, first, hint) => field(app.t(`reports.${name}`), select([...first, ...states], wish[name], { on: { change: (e) => { wish[name] = e.target.value; } } }), hint);
  const parts = el("fieldset", { class: "plain", disabled: wish.kind === "dashboard" }, el("legend", {}, app.t("reports.only")),
    el("p", { class: "muted dashboard-note", hidden: wish.kind !== "dashboard" }, app.t("reports.only.dashboard")),
    el("div", { class: "columns" }, Object.entries(FILTERS).filter(([name]) => name !== "since" || about.since).map(([name, values]) => only(name, values.map((v) => [v, app.t(`reports.${name}.${v}`)]))),
      about.sources.length > 1 ? only("source", about.sources.map((s) => [s.name, app.parts.source(s.name)])) : null, about.languages.length > 1 ? only("language", about.languages.map((l) => [l, tongue(app, l)])) : null),
    states.length ? el("div", { class: "columns" }, chooser("baseline", [["", app.t("reports.state.now")]], app.t("reports.baseline.hint")), chooser("compared", [["", app.t("reports.compared.usual")], ["none", app.t("reports.compared.none")]], app.t("reports.compared.hint"))) : null,
    about.audiences?.length ? field(app.t("reports.audience"), select([["", app.t("reports.audience.me")], ...about.audiences.map((x) => [x, x])], wish.audience, { on: { change: (e) => { wish.audience = e.target.value; } } }), app.t("reports.audience.hint")) : null);
  const readers = about.readers.length ? [checks(app, app.t("reports.readers"), about.readers.map((x) => [x, x]), wish.readers), muted(app.t("reports.readers.hint"))] : [];
  return el("details", { class: "more" }, el("summary", {}, app.t("reports.more")), parts, readers);
}

async function show(root, app) {
  const { button, el, field, head, muted, primary, row, select, state, title } = app.parts;
  root.classList.add("reports");
  const about = await app.ask("reports.about", { project: app.project });
  root.append(title(app.t("reports.title")), muted(app.t("reports.intro")));
  if (!about.ready) {
    const file = await app.damaged(); // Then no check is missing, and none is possible.
    if (file) return root.append(file);
    root.append(el("section", { class: "card" }, el("p", {}, state("warn", app.t("reports.none"))), el("p", {}, app.t("reports.none.next")), el("details", { class: "more" }, el("summary", {}, app.t("reports.said")), program(app, about.reason))),
      el("div", { class: "foot" }, primary(app.t("reports.tocheck"), () => app.check())));
    return;
  }
  const wish = wishes.get(app.project) ?? { kind: "html", language: app.language, readers: [], only: {}, baseline: "", compared: "", audience: "" };
  wishes.set(app.project, wish);
  root.append(el("section", { class: "card" }, el("p", {}, state(about.complete && !about.waiting ? "ok" : "warn", app.t(about.waiting ? "reports.waiting" : about.complete ? "reports.complete" : "reports.incomplete", { n: app.number(about.open) }))),
    about.waiting ? row(button(app.t("reports.tocheck"), () => app.check())) : null,
    el("p", { class: "muted" }, app.t("reports.about", { day: day(about.moment), n: app.number(about.outstanding) })), counts(app, about.judge)));
  const language = field(app.t("reports.language"), select(["en", "ar", "both"].map((x) => [x, app.t(`reports.in.${x}`)]), wish.language, { on: { change: (e) => { wish.language = e.target.value; } } }), app.t("reports.language.hint"));
  const more = narrowed(app, about, wish), made = el("section", { class: "result", "aria-live": "off" });
  const chosen = () => { language.hidden = WITHOUT_LANGUAGE.includes(wish.kind); const board = wish.kind === "dashboard"; more.querySelector("fieldset.plain").disabled = board; more.querySelector(".dashboard-note").hidden = !board; };
  const choice = (kind) => el("label", { class: "kind" }, el("input", { type: "radio", name: "kind", value: kind, checked: wish.kind === kind, on: { change: () => { wish.kind = kind; chosen(); } } }),
    el("span", {}, el("strong", {}, app.t(`reports.kind.${kind}`)), el("code", { dir: "ltr" }, ENDINGS[kind] ?? `.${kind}`), el("span", { class: "muted" }, app.t(`reports.for.${kind}`))));
  const group = (name, kinds) => el("fieldset", { class: "kinds" }, el("legend", {}, app.t(`reports.group.${name}`)), kinds.map(choice));
  root.append(head(app.t("reports.choose")), group("people", PEOPLE), group("tables", TABLES), group("programs", PROGRAMS), language, more,
    el("div", { class: "foot" }, primary(app.t("reports.make"), app.attempt(() => make(made, app, about, wish)))), made);
  chosen();
}

export const pages = [{ path: "/project/:project/reports", title: "reports.title", project: true, show }, ...settings];
