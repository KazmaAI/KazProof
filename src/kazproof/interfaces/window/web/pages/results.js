// Overview, checks, documents and what was read from them. What a result means is decided by the commands and only put into words here.
import { back, button, card, check, details, el, empty, facts, field, head, input, link, muted, placed, primary, program, quote, row, select, sense, sentence, source as called, spot as stands, state, tabs, tag, text, to } from "../parts.js";
import * as judged from "../judged.js";
import { standing as present } from "../present.js";

const ROWS = 50, PARTS = 100, SHOWN = 10;
const POINTS = 5; // of one statement. The one that decides can stand against hundreds of pages
const STATES = ["refused", "partly", "unknown", "missing", "picture", "empty", "waiting", "read", "other", "left-out"], MORE = ["changed", "open"];
const TROUBLE = ["refused", "partly", "unknown", "missing", "picture", "empty"];
const TONES = { refused: "error", partly: "warn", unknown: "warn", missing: "warn", picture: "warn", empty: "warn", waiting: "off", read: "ok", other: "off", "left-out": "off" };
const GRADES = { Critical: "critical", High: "high", Medium: "medium" };
const WHY = ["unreadable", "too_large", "link", "unavailable", "pointer", "submodule", "changed_while_reading", "malformed", "unsupported", "excluded", "not_permitted", "limit", "too_many_files", "unrecognized", "missing", "source_unavailable", "missing_revision", "left_out", "denied", "incomplete_sync", "too_old", "withheld", "unsafe_path", "unrendered", "negotiated", "query", "recognition", "connector", "language", "shown", "linked"];
const PATHS = ["left_out", "shown", "linked"]; // Their detail is a name and no sentence.
const ASIDE = ["archived", "draft", "ended"]; // why a document does not count
const SHOWS = { finding: "finding", comparison: "difference" };
const REASONS = ["agreeing", "unlinked", "undecided", "unfound", "undocumented"];
const VERDICTS = ["supported", "contradicted", "partial", "conflict", "insufficient", "out_of_scope", "no_claim"];
const CHECKS = ["watch", "impact", "compare", "translations", "site", "inventory", "doctor"], ALWAYS = ["watch", "impact", "doctor"], DATED = ["watch", "impact", "compare"];
let note = null;  // what the last piece of work left to say, shown once on the overview
let running = "";  // the project of a check that was begun here and has not ended
let today = false;

// Small parts -------------------------------------------------------------------------------------------------------

// A sentence with pieces of its own, such as a path that keeps its direction.
const mix = (app, key, pieces, given = {}, kind = "p") => el(kind, given, app.t(key).split(/\{(\w+)\}/).map((x, n) => n % 2 ? pieces[x] : x));
// Signs that turn the direction or show nothing could make one name look like another.
const plain = (name) => name.replace(/[\u0000-\u001f\u007f-\u009f\u061c\u200b\u200e\u200f\u202a-\u202e\u2066-\u2069\ufeff]/g, (x) => `‹${x.codePointAt(0).toString(16).toUpperCase().padStart(4, "0")}›`);
const named = (value) => el("bdi", { class: "results-file", dir: "ltr" }, plain(value));
const file = (x) => named(`${called(x.source)}/${x.path}`);
// The day in the project, which is the same everywhere on earth.
const day = (iso) => el("time", { datetime: iso, dir: "ltr" }, iso.slice(0, 10));
// A sentence of the program itself. It is always English and never stands alone.
const told = (message) => program(message, { class: "muted results-detail" });
const ends = (main, ...others) => el("div", { class: "foot" }, others, main);
const counted = (app, key, count) => app.t(key, { count: app.number(count) });
const list = (rows, kind = "") => el("ul", { class: `results-plain ${kind && `results-${kind}`}` }, rows.map((x) => el("li", {}, x)));
const sum = (found) => Object.values(found ?? {}).reduce((a, b) => a + b, 0);
const misfit = (x) => x.reason === "language"; // It is written in another language than the project says, so nothing in it was understood.
export const cause = (app, x) => [app.t(`results.why.${WHY.includes(x.reason) ? x.reason : "other"}`), x.at && x.at !== "page" ? [" ", stands(x.at)] : null, misfit(x) ? null : x.detail && !PATHS.includes(x.reason) ? el("span", { class: "muted results-detail", ...(sentence(x.detail) === x.detail ? { lang: "en", dir: "ltr" } : {}) }, sentence(x.detail)) : x.detail ? [" ", named(x.detail)] : null];
const why = (app, x) => [...cause(app, x), misfit(x) ? [" ", to(app.t("results.languages"), place.languages(app))] : null];
// What is lost with a document that decides and that nobody read.
const unheard = (app, x) => (x.decides && ["refused", "partly", "unknown", "picture"].includes(x.state) ? el("div", {}, app.t(x.state === "partly" ? "results.unheard.part" : "results.unheard")) : null);
const grade = (app, x) => x.kind === "finding" ? tag(app.t(`results.severity.${x.grade}`), GRADES[x.grade]) : x.kind === "comparison" ? tag(judged.maybe(app, x, x.grade, app.t(`results.relation.${x.grade}`)), "info") : tag(app.t(`results.kind.${x.kind}`), "decide");
const language = (app, tag_) => { try { return new Intl.DisplayNames(app.language, { type: "language" }).of(tag_); } catch { return tag_; } };

const place = {
  overview: (app) => `/project/${app.project}`,
  list: (app, given = {}) => `/project/${app.project}/documents/list/${new URLSearchParams(given)}`,
  said: (app, given = {}) => `/project/${app.project}/documents/statements/${new URLSearchParams(given)}`,
  file: (app, x, given = {}) => `/project/${app.project}/documents/file/${encodeURIComponent(x.source)}/${encodeURIComponent(x.path)}/${new URLSearchParams(given)}`,
  point: (app, x) => `/project/${app.project}/review/${x.kind}/${x.id}`,
  review: (app) => `/project/${app.project}/review`,
  lacking: (app, what) => `/project/${app.project}/review/evidence/${what}`,
  correct: (app) => `/project/${app.project}/correct`,
  languages: (app) => `/project/${app.project}/settings/languages`,
  pairs: (app) => `/project/${app.project}/settings/pairs`,
  sources: (app) => `/project/${app.project}/settings/sources`,
  runs: (app) => `/project/${app.project}/care`,
  report: (app) => `/project/${app.project}/reports`,
};

// What happened, what is kept, what to do. The sentence of the program stands below it, for whoever has to help.
function broken(app, problem, key = "results.broken") {
  return card(state("error", app.t(key)), text(app.t(`${key}.kept`)), text(app.t(`${key}.do`)), told(problem.message),
    row(button(app.t("app.again"), () => app.go(location.hash.slice(1))), button(app.t("results.care"), () => app.go(place.runs(app)))));
}

// Shows first what is stored, and then how the files are now, because that look takes a while with thousands of them. `ask` gets whether to look.
// `enough` tells whether what is stored can stand alone, and `same` whether the look brought something new. Nobody loses the row where the keyboard is.
async function looking(app, root, ask, draw, { enough = () => true, same, above }) {
  const line = el("div", { role: "status", class: "results-looking" }, muted(app.t("results.looking"))), box = el("div");
  // The row keeps its height only if somebody has seen the sentence in it. Otherwise it would be a hole, or the page would jump.
  const quiet = () => { line.replaceChildren(); line.classList.toggle("results-kept", !line.closest(".coming")); };
  const show = (found) => { quiet(); box.replaceChildren(...draw(found).flat().filter(Boolean)); };
  root.append(line, box);
  above?.before(line);
  const first = await ask(false), whole = enough(first);
  if (whole) { show(first); line.append(muted(app.t("results.looking"))); }
  const late = ask(true).then((found) => {
    if (whole && same(found, first)) quiet();
    else if (whole && box.contains(document.activeElement)) line.replaceChildren(row(state("warn", app.t("results.looked.changed")), button(app.t("results.look"), () => show(found))));
    else show(found);
  });
  if (!whole) return late;
  late.catch((problem) => { console.warn(problem); line.replaceChildren(muted(app.t("results.looked.not"))); });
  await Promise.race([late.catch(() => {}), new Promise((go) => setTimeout(go, 600))]);
}

// Work that takes long. Whatever comes of it is said on the overview, also if somebody looked at another page meanwhile.
async function work(app, action, given) {
  const project = app.project, about = place.overview(app);
  running = project;
  try {
    const done = await app.start(`results.${action}`, { project, ...given }, { title: app.t(`results.do.${action}`) });
    note = { project, tone: "ok", key: "results.done" };
    return done;
  } catch (problem) {
    note = problem.code === 130 ? { project, tone: "warn", key: "results.stopped" } : { project, tone: "error", key: "results.failed", detail: problem.message };
    return null;
  } finally {
    running = "";
    if (location.hash === `#${about}`) app.go(about);
    else app.say(app.t(note.key), note.tone);
  }
}

// Overview ----------------------------------------------------------------------------------------------------------

function answer(app, seen, act) {
  const whole = seen.reach === "complete"; // The program decides in one place whether the check may be called complete, for this page and for every report.
  const { check: last, interrupted: halted, next } = seen, changed = sum(seen.now?.files), busy = running === app.project || halted?.under_way;
  const [tone, key] = busy ? ["busy", "running"] : halted ? ["warn", "stopped"] : !last ? seen.begun ? ["warn", "begun"] : ["off", next === "add" ? "empty" : "never"]
    : changed || seen.outdated.length ? ["warn", "changed"] : whole ? ["ok", "complete"] : ["warn", "incomplete"];
  const go = {
    add: () => primary(app.t("results.look"), act.again), wait: () => primary(app.t("results.look"), act.again), check: () => primary(app.t("results.check"), act.check), continue: () => primary(app.t("results.continue"), act.resume),
    judge: () => primary(app.t(seen.judge.judged ? "judge.next.on" : "judge.next.go"), () => app.go(judged.place(app))),
    review: () => primary(app.t("results.review"), () => app.go(place.review(app))), correct: () => primary(app.t("results.correct"), () => app.go(place.correct(app))), languages: () => primary(app.t("results.languages"), () => app.go(place.languages(app))), documents: () => primary(app.t("results.unread"), () => app.go(place.list(app, { state: TROUBLE.join(" ") }))), report: () => primary(app.t("results.report"), () => app.go(place.report(app))),
    evidence: () => primary(app.t("results.evidence"), () => app.go(place.lacking(app, seen.standing.agreeing ? "agrees" : seen.standing.unlinked ? "evidence" : "proof"))),
  };
  const step = busy ? "wait" : ["judge", "review", "documents"].includes(next) && seen.listed.some((x) => x.why.some(misfit)) ? "languages" : judged.first(seen, next) ? "judge" : next === "report" && !seen.complete && (seen.standing.agreeing || seen.standing.unlinked || weak(seen)) ? "evidence" : next; // A report settles nothing that is still open.
  const about = busy && !last ? "running.first" : key === "complete" && seen.files.waiting ? "complete.waiting" : key === "complete" && (seen.waiting.total || seen.waiting.findings) ? "complete.findings" : key === "incomplete" && seen.reach === "waiting" ? "incomplete.waiting" : `${key}.about`;
  return card(
    el("h2", { class: "results-standing" }, state(tone, app.t(`results.now.${key}`))),
    last ? mix(app, "results.last", { time: app.time(last.finished), day: day(last.moment) }) : null,
    step === "judge" ? el("div", { class: "judge-next" }, el("p", { class: "judge-count" }, app.t("judge.found", { count: app.number(seen.judge.waiting.total) })), text(app.t("judge.next"))) : null,
    text(app.t(`results.now.${about}`)),
    last && !busy && !halted && (!whole || seen.files.waiting) ? open(app, seen) : null,
    busy ? null : pairs(app, seen.languages),
    seen.outdated.includes("statements") && !changed ? muted(app.t("results.outdated.statements")) : null,
    step === "judge" ? null : muted(app.t(`results.step.${step}`)),
    ends(go[step](), step === "judge" ? to(app.t("judge.next.self"), place.review(app)) : null, ["check", "wait", "add"].includes(step) ? null : button(app.t("results.check"), act.check)),
    seen.as_of.slice(0, 10) !== seen.seen_at.slice(0, 10) && !["wait", "add"].includes(step) ? dated(app, seen) : null);
}

const dated = (app, seen) => check(app.t("results.today"), today, (on) => { today = on; }, mix(app, "results.today.about", { day: day(seen.as_of) }, { class: "below" }, "span"));

// Statements whose evidence was compared and does not show enough.
const weak = ({ standing: x }) => (x.verdicts.insufficient ?? 0) + (x.verdicts.partial ?? 0) - x.undecided;
// Findings are listed until somebody verified their correction. These are the ones that nobody has decided yet.
const undecided = (waits) => waits.findings - waits.correct - waits.corrected;

// Why a check is not complete. Each line is a number, and none of them says that something is wrong.
function open(app, seen) {
  const { standing: found, files, waiting: waits } = seen;
  const lead = { agreeing: "agrees", unlinked: "evidence", unproven: "proof" }; // Here a person can do something about it.
  const lines = [[["refused", "partly", "unknown"].reduce((n, k) => n + (files[k] ?? 0), 0), "unread"], [files.waiting, "waiting"], [seen.sources.filter((x) => x.gaps.length).length, "gaps"], [seen.never_read.length, "never"], [waits.decide, "open"], [waits.correct, "correct"], [waits.corrected, "corrected"], [waits.uncompared, "uncompared"], ...REASONS.map((x) => [found[x], x]), [weak(seen), "unproven"]].filter(([n]) => n);
  const kinds = { findings: undecided(waits), differences: waits.kinds.comparison ?? 0 };
  kinds.questions = waits.decide - kinds.findings - kinds.differences;
  const of = Object.values(kinds).filter((n) => n > 0).length > 1 ? muted(app.t("results.incomplete.open.of", Object.fromEntries(Object.entries(kinds).map(([k, n]) => [k, app.number(Math.max(0, n))])))) : null;
  return lines.length ? el("div", {}, text(app.t("results.incomplete")), list(lines.map(([n, key]) => { const said = counted(app, `results.incomplete.${key}`, n); return lead[key] ? [to(said, place.lacking(app, lead[key])), key === "unlinked" ? without(app, found) : null] : [said, key === "open" ? of : null]; }))) : null;
}

// Which of the statements without evidence a person has to look at. The report counts those that nobody classified on a line of their own, so the page names them too.
const without = (app, found) => [found.stated ? muted(app.t("results.incomplete.stated", { count: app.number(found.stated) })) : null, found.unclassified ? muted(counted(app, "results.incomplete.unclassified", found.unclassified)) : null];

// Whether the documents in two languages are compared with each other. Without this line, nobody learns that a difference between them stays unseen.
function pairs(app, found) {
  if (!found) return null;
  const many = (rows) => new Intl.ListFormat(app.language).format(rows.map((x) => language(app, x.language))), none = found.apart ? [] : found.pairs.filter((x) => !x.paired), some = found.apart ? [] : found.pairs.filter((x) => x.paired && x.alone);
  return [none.length ? el("div", { class: "results-pairs" }, state("warn", app.t("results.pairs.none", { first: language(app, found.pairs[0].original), second: many(none) })), text(app.t("results.pairs.none.about")), row(button(app.t("results.pairs.set"), () => app.go(place.pairs(app))))) : null,
    some.map((x) => el("p", { class: "muted" }, app.t("results.pairs.some", { language: language(app, x.language), count: app.number(x.alone) }), " ", to(app.t("results.pairs.look"), place.pairs(app)))),
    found.apart ? el("p", { class: "muted" }, app.t("results.pairs.apart"), " ", to(app.t("results.pairs.look"), place.pairs(app))) : null];
}

// With what to begin, and why. The list in Review and the text for an agent have the same order.
function begins(app, found) {
  if (!found) return null;
  return el("div", { class: "results-begin" }, text(app.t(`results.begin.${found.stage}`, { count: app.number(found.count) })), found.places > 1 ? el("p", {}, app.t("results.begin.document", { count: app.number(found.places) }), " ", named(placed(found.document))) : null);
}

function waiting(app, seen) {
  const { waiting: found } = seen, checked = Boolean(seen.check);
  const asked = Object.entries(found.kinds).filter(([k]) => ["recheck", "undecided", "uncertain", "unclassified"].includes(k));
  const causes = sum(Object.fromEntries(Object.entries(found.kinds).filter(([k]) => ["disputed", "correct", "approve", "apply", "record", "verify"].includes(k))));
  const old = seen.earlier ? to(`${app.t("earlier.title")}: ${app.number(seen.earlier)}`, `/project/${app.project}/earlier`) : null;
  if (!found.total && !found.findings) return checked || old ? card(head(app.t("results.waits")), checked ? [text(app.t("results.waits.none")), muted(app.t("results.waits.scope"))] : null, old ? row(old) : null) : null;
  const part = (key, count, rows, more) => el("div", { class: "results-part" }, el("h3", {}, counted(app, key, count)), rows, more);
  const numbers = (group, entries) => el("dl", { class: "results-numbers" }, entries.map(([k, n]) => el("div", {}, el("dt", {}, group === "relation" ? maybe(k) : app.t(`results.${group}.${k}`)), el("dd", {}, app.number(n)))));
  const maybe = (k) => judged.maybe(app, { who: seen.judge?.on && seen.judge.waiting.total ? "rules" : "" }, k, app.t(`results.relation.${k}`));
  return card(head(app.t("results.waits")), begins(app, judged.first(seen, seen.next) ? null : seen.begin), judged.counts(app, seen.judge && { on: seen.judge.on, rules: seen.judge.waiting.total, ai: seen.judge.judged }),
    found.findings ? part("results.findings", found.findings, row(Object.entries(found.severity).map(([k, n]) => tag(`${app.t(`results.severity.${k}`)}: ${app.number(n)}`, GRADES[k]))), [found.correct || found.corrected ? text(counted(app, "results.findings.open", undecided(found))) : null, found.correct ? text(counted(app, "results.incomplete.correct", found.correct)) : null, found.corrected ? text(counted(app, "results.incomplete.corrected", found.corrected)) : null, found.uncompared ? text(counted(app, "results.incomplete.uncompared", found.uncompared)) : null, causes && causes < found.findings ? muted(counted(app, "results.causes", causes)) : null]) : null,
    found.kinds.comparison ? part("results.differences", found.kinds.comparison, numbers("relation", Object.entries(found.relations))) : null,
    asked.length ? part("results.questions", asked.reduce((a, [, n]) => a + n, 0), numbers("kind", asked)) : null,
    row(found.decide ? to(app.t("results.review"), place.review(app)) : null, found.correct || found.corrected ? to(app.t("results.correct"), place.correct(app)) : null, old));
}

function changes(app, rows, total) {
  const line = (x) => [el("span", { class: "results-change" }, app.t(`results.change.${x.change}`)), " ", x.change === "gone" ? file(x) : to(file(x), place.file(app, x)), x.before ? [" ", el("span", { class: "muted" }, app.t("results.before"), " ", named(x.before))] : null];
  return [list(rows.map(line), "lines"), total > rows.length ? muted(counted(app, "results.more", total - rows.length)) : null];
}

function fresh(app, seen) {
  const { now, since } = seen, disk = sum(now?.files), parts = [];
  if (!seen.check) return null;
  if (disk) parts.push(el("h3", {}, counted(app, "results.new.disk", disk)), muted(app.t("results.new.disk.about")), ...changes(app, now.listed, disk));
  if (since) {
    const files = sum(since.files), added = since.listed_points.filter((x) => x.change === "new"), over = since.points.over ?? 0, ended = since.listed_points.length - added.length;
    parts.push(mix(app, "results.new.since", { time: app.time(seen.before.finished) }));
    if (files) parts.push(el("h3", {}, counted(app, "results.new.files", files)), ...changes(app, since.listed_files, files));
    if (added.length) parts.push(el("h3", {}, counted(app, "results.new.points", since.points.new)), el("ul", { class: "results-plain results-points" }, added.map((x) => el("li", {}, spot(app, x)))), since.points.new > added.length ? muted(counted(app, "results.more", since.points.new - added.length)) : null);
    if (over) parts.push(details(counted(app, "results.new.over", over), el("ul", { class: "results-plain results-points" }, since.listed_points.filter((x) => x.change === "over").map((x) => el("li", {}, spot(app, x)))), over > ended ? muted(counted(app, "results.more", over - ended)) : null)), parts.at(-1).classList.add("results-over");
    if (!files && !added.length && !over) parts.push(text(app.t("results.new.none")));
  } else if (!disk) parts.push(text(app.t("results.new.first")));
  return card(head(app.t("results.new")), ...parts);
}

// One thing that waits, with what the document says and what is wrong with it.
const spot = (app, x) => [row(grade(app, x), x.path ? el("span", {}, file(x), x.line ? el("span", { class: "muted" }, ` · ${app.t("results.line", { line: app.number(x.line) })}`) : null) : null, el("span", { class: "gap" }), button(app.t("results.show"), () => app.go(place.point(app, x)), { "aria-label": `${app.t("results.show")}: ${x.text || x.path || ""}` })),
  x.text ? quote(x.text.replaceAll("\uFFFC", "[…]")) : null, present(app, x.today), x.told ? ours(x.told) : null];
// A sentence of the program about a document. What has no words in the language of the window is marked as English.
const ours = (value) => { const said = sentence(value); return el("p", { class: "muted", dir: sense(said), ...(said === value && document.documentElement.lang !== "en" ? { lang: "en" } : {}) }, said); };

function unread(app, seen) {
  const silent = seen.now?.not_asked ?? [], gaps = seen.sources.flatMap((s) => s.gaps.map((g) => ({ ...g, source: s.source }))), left = seen.files["left-out"] ?? 0;
  if (!seen.check && !seen.unread && !gaps.length && !seen.begun) return null;
  const parts = [];
  if (gaps.length) parts.push(list(gaps.map((g) => [named(called(g.source)), g.subject !== g.source && g.subject !== "*" ? [" ", named(g.subject)] : null, ": ", why(app, { ...g, at: "" })]), "lines"));
  if (seen.unread) parts.push(text(counted(app, "results.missed.count", seen.unread)), list(seen.listed.map((x) => [x.decides ? [tag(app.t("results.decides"), "decide"), " "] : null, state(TONES[x.state], app.t(`results.state.${x.state}`)), " ", to(file(x), place.file(app, x)), x.why.length ? el("div", {}, why(app, x.why[0])) : null, unheard(app, x)]), "lines"),
    row(button(app.t("results.unread"), () => app.go(place.list(app, { state: TROUBLE.join(" ") })))));
  if (seen.never_read.length) parts.push(mix(app, "results.missed.never", { sources: seen.never_read.map((x, n) => [n ? " " : "", named(called(x))]) }));
  if (left) parts.push(row(text(counted(app, "results.missed.left", left)), to(app.t("results.show"), place.list(app, { state: "left-out" }), { "aria-label": `${app.t("results.show")}: ${app.t("results.state.left-out")}` })));
  if (silent.length) parts.push(mix(app, "results.missed.silent", { sources: silent.map((x, n) => [n ? " " : "", named(called(x))]) }, { class: "muted" }));
  if (seen.files.waiting) parts.push(row(text(counted(app, "results.incomplete.waiting", seen.files.waiting)), to(app.t("results.show"), place.list(app, { state: "waiting" }), { "aria-label": `${app.t("results.show")}: ${app.t("results.state.waiting")}` })));
  if (!parts.length) parts.push(text(app.t("results.missed.none")));
  return card(head(app.t("results.missed")), ...parts);
}

// Documents that hold no more or not yet, by their own words, their date or a later edition. The program names them if it knows any, those first that would decide otherwise.
function aside(app, seen) {
  const all = Array.isArray(seen.aside) ? seen.aside : [];
  if (!all.length) return null;
  const one = (x) => [x.governs ? [tag(app.t("results.decides.not"), "medium"), " "] : null, to(file(x), place.file(app, x)), ASIDE.includes(x.state) ? el("span", { class: "muted" }, " · ", app.t(`results.aside.${x.state}`)) : null, x.told ? quote(x.told) : null];
  return card(head(app.t("results.aside")), text(app.t("results.aside.about")), list(all.slice(0, SHOWN).map(one), "lines"),
    all.length > SHOWN ? details(counted(app, "results.more", all.length - SHOWN), list(all.slice(SHOWN).map(one), "lines")) : null, muted(app.t("results.aside.change")), row(to(app.t("results.aside.sources"), place.sources(app))));
}

function sources(app, seen) {
  const states = (found) => Object.entries(found).filter(([k]) => k !== "left-out").map(([k, n]) => el("div", {}, `${app.t(`results.state.${k}`)}: ${app.number(n)}`));
  return card(head(app.t("results.sources")), el("ul", { class: "results-plain results-sources" }, seen.sources.map((x) => el("li", {},
    el("div", {}, to(named(called(x.source)), place.list(app, { source: x.source, state: [...STATES].join(" ") })), el("div", { class: "muted" }, app.t(`results.role.${x.role}`))),
    el("div", {}, sum(x.files) ? states(x.files) : app.t("results.sources.none")),
    el("div", { class: "muted" }, x.captured ? mix(app, "results.sources.read", { time: app.time(x.captured) }) : app.t("results.sources.never"))))));
}

function earlier(app, seen) {
  if (seen.runs.length < 2) return null;
  return card(head(app.t("results.runs")), list(seen.runs.map((x) => [app.time(x.finished), " · ", app.t(`results.run.${x.operation}`)]), "lines"), row(to(app.t("results.runs.all"), place.runs(app))));
}

// Checks of their own. Each says in one sentence what it is for, and only those are offered that find something to look at here.
function checks(app, seen) {
  const fits = CHECKS.filter((x) => ALWAYS.includes(x) || seen.checks.includes(x));
  const line = (name) => {
    const box = el("div", { role: "status", class: "results-told" });
    const act = async () => {
      box.replaceChildren();
      const given = { project: app.project, ...(today && DATED.includes(name) ? { today } : {}) };
      try {
        const found = name === "doctor" ? await app.ask("results.doctor", given) : (await app.start(`results.${name}`, given, { title: app.t(`results.do.${name}`) })).result;
        box.append(...(name === "doctor" ? settled(app, found) : outcome(app, name, found)));
      } catch (problem) {
        box.append(problem.code === 130 ? state("warn", app.t("results.stopped")) : el("div", {}, state("error", app.t("results.failed")), told(problem.message)));
      }
    };
    const go = button(app.t(`results.more.${name}`), app.attempt(act), { disabled: !seen.begun && ["watch"].includes(name) });
    return el("li", {}, el("div", {}, text(app.t(`results.more.${name}.about`)), box), go);
  };
  return details(app.t("results.checks"), muted(app.t("results.checks.about")), el("ul", { class: "results-plain results-checks" }, fits.map(line)));
}

function outcome(app, name, found) {
  const numbers = Object.entries(found.numbers), kept = name !== "impact";
  return [
    state(found.completeness === "complete" ? "ok" : "warn", app.t(found.completeness === "complete" ? "results.outcome.complete" : "results.outcome.partial")),
    numbers.length ? el("dl", { class: "results-numbers" }, numbers.map(([k, n]) => el("div", {}, el("dt", {}, app.t(`results.number.${k.replaceAll(" ", "_")}`)), el("dd", {}, app.number(n))))) : text(app.t(["watch", "impact"].includes(name) ? "results.outcome.same" : "results.outcome.none")),
    found.answers?.length ? el("ul", { class: "results-plain results-points" }, found.answers.map((x) => el("li", {}, row(file(x), el("span", { class: "muted" }, app.t("results.outcome.answer", { before: verdict(app, x.before), after: verdict(app, x.after) }))), quote(x.text)))) : null,
    muted(app.t(kept ? "results.outcome.kept" : "results.outcome.lost")),
    kept ? row(to(app.t("results.look"), place.overview(app))) : null].filter(Boolean);
}
const verdict = (app, value) => VERDICTS.includes(value) ? app.t(`results.verdict.${value}`) : app.t("results.verdict.none");

const settled = (app, found) => [state("ok", app.t("results.doctor.read")), list([
  app.t("results.doctor.languages", { languages: found.languages.map((x) => language(app, x)).join(app.language === "ar" ? "، " : ", ") }), counted(app, "results.doctor.sources", found.sources.length), counted(app, "results.doctor.rules", found.rules.length)])];

async function overview(root, app) {
  const project = app.project, asked = app.begin === project, left = note?.project === project ? note : null, given = () => (today ? { today } : {});
  note = app.begin = null;
  let seen, upper;
  const begin = (action, asked) => { const done = work(app, action, asked); upper.replaceChildren(answer(app, seen, act)); return done; };
  const act = { again: () => app.go(place.overview(app)), check: app.attempt(() => begin("check", given())), resume: app.attempt(() => begin("continue", {})) };
  const draw = (found) => {
    seen = found;
    upper = el("div", {}, answer(app, seen, act));
    return [upper, el("div", { class: "results-pair" }, [waiting, fresh, unread, aside, sources, earlier].map((x) => x(app, seen)))];
  };
  const above = left ? card(state(left.tone, app.t(left.key)), text(app.t(`${left.key}.about`)), left.detail ? told(left.detail) : null) : null;
  root.append(el("h1", {}, app.t("results.title")), above ?? "");
  try { await looking(app, root, async (now) => (await app.ask("results.status", { project, now })).result, draw, { above, same: (found, first) => !sum(found.now.files) && !found.now.not_asked.length && found.next === first.next }); }
  catch (problem) { root.querySelector(".results-looking").remove(); root.append(await app.damaged() ?? broken(app, problem)); return; }
  root.append(checks(app, seen));
  if (asked && running !== project && !seen.interrupted?.under_way) act.check(); // Somebody pressed “Check now” on another page.
}

// Documents and statements -------------------------------------------------------------------------------------------

// The part of a long list stands in the address, so that going back finds it again.
function pager(app, shown, skip, total, go) {
  if (total <= shown && !skip) return null;
  return el("nav", { class: "pages", "aria-label": app.t("app.parts") }, button(app.t("app.earlier.part"), () => go(Math.max(0, skip - ROWS)), { class: "small", disabled: !skip }),
    muted(app.t("app.part", { from: app.number(shown ? skip + 1 : 0), to: app.number(skip + shown), total: app.number(total) })), button(app.t("app.next.part"), () => go(skip + ROWS), { class: "small", disabled: skip + shown >= total }));
}

const modes = (app, now) => tabs(app.t("results.documents"), [["list", "results.documents"], ["said", "results.statements"]].map(([k, key]) => [app.t(key), place[k](app), k === now]));

function search(app, label, asked, extra, go) {
  const box = input(asked.find ?? "", { type: "search" });
  const send = (event) => { event?.preventDefault(); go({ find: box.value.trim() }); };
  return el("form", { role: "search", class: "results-search", on: { submit: send } }, field(app.t(label), box), extra, el("button", { type: "submit" }, app.t("results.search")));
}
const tidy = (given) => Object.fromEntries(Object.entries(given).filter(([k, v]) => v && !(k === "skip" && !Number(v))));

const nothing = (app) => empty(app.t("results.now.never"), app.t("results.waits.unchecked"), primary(app.t("results.overview"), () => app.go(place.overview(app))));

async function documents(root, app, asked) {
  const skip = Math.max(0, parseInt(asked.skip ?? "0", 10) || 0), states = (asked.state ?? "").split(" ").filter((x) => [...STATES, ...MORE].includes(x)), chosen = states.join(" ");
  const go = (given) => app.go(place.list(app, tidy({ ...asked, skip: 0, ...given })));
  const given = { project: app.project, limit: ROWS, skip, ...(states.length ? { states } : {}), ...(asked.find ? { find: asked.find } : {}), ...(asked.source ? { source: asked.source } : {}) };
  const usual = [["", app.t("results.filter.usual")], [TROUBLE.join(" "), app.t("results.filter.trouble")]], all = [...usual, ...MORE.map((x) => [x, app.t(`results.filter.${x}`)]), ...STATES.map((x) => [x, app.t(`results.state.${x}`)])];
  if (!all.some(([k]) => k === chosen)) all.push([chosen, app.t("results.filter.several")]);
  const which = select(all, chosen, { on: { change: (e) => go({ state: e.target.value }) } });
  const draw = (found) => {
    for (const x of which.options) if (x.value in found.counts) x.textContent = `${all.find(([k]) => k === x.value)[1]}: ${app.number(found.counts[x.value])}`;
    const total = el("p", { role: "status" }, counted(app, "results.documents.count", found.total));
    if (!found.documents.length) return [total, asked.find || chosen || asked.source || skip ? empty(app.t("results.nofit"), app.t("results.documents.nofit"), button(app.t("app.allagain"), () => app.go(place.list(app)))) : empty(app.t("results.documents.none"), app.t("results.documents.none.about"), primary(app.t("results.overview"), () => app.go(place.overview(app))))];
    return [total, el("ul", { class: "results-plain results-files" }, found.documents.map((x) => el("li", {},
      el("div", {}, to(file(x), place.file(app, x)), x.why.length ? el("div", {}, why(app, x.why[0])) : null, unheard(app, x), x.before ? el("div", { class: "muted" }, app.t("results.before"), " ", named(x.before)) : null),
      el("div", {}, state(TONES[x.state], app.t(`results.state.${x.state}`)), x.change ? el("div", { class: "muted" }, app.t(`results.change.${x.change}`)) : null),
      el("div", { class: "muted" }, x.statements ? el("div", {}, counted(app, "results.statements.count", x.statements)) : null, x.open ? el("div", {}, el("strong", {}, counted(app, "results.here", x.open))) : null)))),
    pager(app, found.documents.length, skip, found.total, (to_) => go({ skip: to_ }))];
  };
  root.append(el("h1", {}, app.t("results.documents")), text(app.t("results.documents.about")), modes(app, "list"), search(app, "results.search.documents", asked, field(app.t("results.filter"), which), go));
  if (asked.source) root.append(row(mix(app, "results.filter.source", { source: named(called(asked.source)) }), link(app.t("results.filter.sources"), () => go({ source: "" }))));
  const bare = (x) => JSON.stringify([x.documents, x.total, x.counts]);
  try { await looking(app, root, async (now) => (await app.ask("results.documents", { ...given, now })).result, draw, { enough: (first) => first.workspace && !states.includes("changed"), same: (found, first) => bare(found) === bare(first) }); }
  catch (problem) { root.querySelector(".results-looking").remove(); root.append(await app.damaged() ?? broken(app, problem)); }
}

// One statement with its place, what was answered and what waits there.
function statement(app, x, where) {
  return el("li", {}, row(where ? to(file(x), place.file(app, x)) : null, el("span", { class: "muted" }, x.line ? app.t("results.line", { line: app.number(x.line) }) : x.at ? stands(x.at) : null, x.context.at(-1)?.trim() ? [" · ", el("bdi", { dir: "auto" }, x.context.at(-1))] : null), el("span", { class: "gap" }), tag(app.t(`results.sort.${x.disposition}`))),
    quote(x.text, { lang: x.language }), present(app, x.today, { lang: x.language }), x.answers.map((a) => el("p", { class: "muted" }, `${app.t(`results.question.${a.question}`)}: ${verdict(app, a.verdict)}`, a.basis === "imported" ? ` · ${app.t("review.earlieraudit")}` : null, judged.beside(app, { judged: "ai", reviewed: "person" }[a.basis]))),
    x.open.slice(0, POINTS).map((p) => row(grade(app, p), to(app.t(`results.show.${SHOWS[p.kind] ?? "question"}`), place.point(app, p), { "aria-label": `${app.t(`results.show.${SHOWS[p.kind] ?? "question"}`)}: ${x.text}` }))), x.open.length > POINTS ? muted(counted(app, "results.more", x.open.length - POINTS)) : null);
}

async function statements(root, app, asked) {
  const skip = Math.max(0, parseInt(asked.skip ?? "0", 10) || 0), go = (given) => app.go(place.said(app, tidy({ ...asked, skip: 0, ...given })));
  root.append(el("h1", {}, app.t("results.statements")), text(app.t("results.statements.about")), modes(app, "said"));
  let found;
  try { found = (await app.ask("results.statements", { project: app.project, limit: ROWS, skip, ...(asked.find ? { find: asked.find } : {}) })).result; }
  catch (problem) {
    // Without a check there is nothing to ask for. Everything else that goes wrong is told.
    const begun = await app.ask("results.documents", { project: app.project, limit: 1 }).then(({ result }) => result.workspace, () => true);
    root.append(begun ? await app.damaged() ?? broken(app, problem) : nothing(app));
    return;
  }
  root.append(search(app, "results.search.statements", asked, null, go), el("p", { role: "status" }, counted(app, "results.statements.count", found.total)));
  if (!found.statements.length) root.append(asked.find || skip ? empty(app.t("results.nofit"), app.t("results.statements.nofit"), button(app.t("app.allagain"), () => app.go(place.said(app)))) : empty(app.t("results.statements.none"), app.t("results.statements.none.about"), primary(app.t("results.overview"), () => app.go(place.overview(app)))));
  else root.append(el("ul", { class: "results-plain results-points" }, found.statements.map((x) => statement(app, x, true))), pager(app, found.statements.length, skip, found.total, (to) => go({ skip: to })) ?? "");
}

async function one(root, app, source, path, asked) {
  const about = { project: app.project, source, path }, skip = Math.max(0, parseInt(asked.skip ?? "0", 10) || 0), whole = parts(app, about);
  let said;
  const draw = ({ documents: [x] }) => {
    if (!x) return [empty(app.t("results.document.gone"), app.t("results.document.gone.about"), primary(app.t("results.documents.back"), () => app.go(place.list(app))))];
    const inside = new Set((said?.statements ?? []).flatMap((s) => s.open.map((p) => p.id))), other = x.points.filter((p) => !inside.has(p.id)).slice(0, 20);
    return [
      card(state(TONES[x.state], app.t(`results.state.${x.state}`)), text(app.t(`results.state.${x.state}.about`)), x.why.length ? list(x.why.map((w) => why(app, w)), "lines") : null, unheard(app, x), x.more ? muted(counted(app, "results.more", x.more)) : null,
        x.change ? el("p", {}, el("strong", {}, app.t(`results.change.${x.change}`)), " ", app.t("results.change.about")) : null, x.before ? el("p", { class: "muted" }, app.t("results.before"), " ", named(x.before)) : null,
        facts([[app.t("results.source"), named(called(x.source))], x.language ? [app.t("results.language"), language(app, x.language)] : null, x.size === null ? null : [app.t("results.size"), app.size(x.size)]]),
        x.change || ["waiting", "refused"].includes(x.state) ? ends(primary(app.t("results.overview"), () => app.go(place.overview(app)))) : null),
      x.open ? card(head(counted(app, "results.here", x.open)), text(app.t("results.here.about")), other.length ? list(other.map((p) => row(grade(app, p), to(app.t(`results.show.${SHOWS[p.kind] ?? "question"}`), place.point(app, p))))) : null,
        row(x.points.some((p) => p.status === "open") ? to(app.t("results.review"), place.review(app)) : null, x.points.some((p) => p.status !== "open") ? to(app.t("results.correct"), place.correct(app)) : null)) : null,
      ...(said && ["read", "partly"].includes(x.state) ? [head(counted(app, "results.statements.count", said.total)), said.total ? el("ul", { class: "results-plain results-points" }, said.statements.map((s) => statement(app, s, false))) : text(app.t("results.statements.nothere")),
        pager(app, said.statements.length, skip, said.total, (to_) => app.go(place.file(app, x, tidy({ skip: to_ })))), whole] : [])];
  };
  const ask = async (now) => {
    const found = (await app.ask("results.documents", { ...about, now })).result;
    if (found.workspace && found.documents.length) said ??= (await app.ask("results.statements", { ...about, limit: ROWS, skip })).result;
    return found;
  };
  root.append(back(app.t("results.documents.back"), place.list(app)), el("h1", { class: "results-file" }, named(path)));
  try { await looking(app, root, ask, draw, { enough: (first) => first.documents.length > 0, same: (found, first) => JSON.stringify(found.documents) === JSON.stringify(first.documents) }); }
  catch (problem) { root.querySelector(".results-looking").remove(); root.append(await app.damaged() ?? broken(app, problem)); }
}

// Everything that was read, loaded when somebody opens it.
function parts(app, about) {
  const rows = el("ul", { class: "results-plain results-lines" }), more = button(app.t("results.read.more"), app.attempt(() => next())), count = el("p", { class: "muted" });
  let skip = 0;
  const next = async () => {
    const found = (await app.ask("results.read", { ...about, limit: PARTS, skip })).result;
    skip += found.parts.length;
    rows.append(...found.parts.map((p) => el("li", {}, el("span", { class: "muted" }, stands(p.at)), " ", el("span", { dir: "auto", class: "results-said" }, p.text), p.confidence !== undefined ? el("span", { class: "muted" }, " ", app.t("results.read.sure", { part: app.number(p.confidence) })) : null)));
    count.textContent = app.t("app.part", { from: app.number(skip ? 1 : 0), to: app.number(skip), total: app.number(found.total) });
    more.hidden = skip >= found.total;
  };
  return details(app.t("results.read"), () => { app.attempt(next)(); return [muted(app.t("results.read.about")), rows, count, more]; });
}

function browse(root, app, rest) {
  const [mode, ...more] = rest.split("/"), asked = (text_) => Object.fromEntries(new URLSearchParams(text_ ?? ""));
  if (mode === "file") return one(root, app, decodeURIComponent(more[0] ?? ""), decodeURIComponent(more[1] ?? ""), asked(more[2]));
  return mode === "statements" ? statements(root, app, asked(more[0])) : documents(root, app, asked(more[0]));
}

export const pages = [
  { path: "/project/:project", title: "results.title", project: true, show: overview },
  { path: "/project/:project/documents", title: "results.documents", project: true, show: browse },
];
