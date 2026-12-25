// Two places of a project: states that somebody approved, and the care of everything that is stored.
import { button, card, code, confirm, el, facts as pairs, field, head, input, link, muted, primary, program, quote, row, select, sentence, state, tabs, tag, text, title, sense } from "../parts.js";

// What the program says in a refusal, and the name of the text that explains it. The first one that fits counts.
const SAID = [
  ["already exists, choose a new", "exists"], ["is a file, name a folder", "exists"], ["choose the folder with its whole path", "path"], ["there is no such folder", "nofolder"], ["cannot be the name of a file", "filename"], ["cannot be the name of a folder", "name"], ["nothing can be written there, the folder overlaps", "inside"],
  ["state override requires", "path"], ["overlaps", "inside"], ["backup.json is missing", "nobackup"], ["belongs to project", "foreign"], ["another person has to approve", "self"], ["needs --until", "until"], ["expects a UTC time in the future", "future"],
  ["the label cannot last longer", "longer"], ["needs --reason", "reason"], ["needs a reason", "reason"], ["no accepted finding that still counts", "noexception"], ["the baseline cannot be verified", "altered"], ["nothing was checked yet", "nothing"],
  ["nothing was evaluated", "nothing"], ["stopped", "stopped"], ["another program is using", "busy"], ["another process is", "busy"], ["is already running", "busy"], ["needs kazproof workspace upgrade", "older"], ["is newer than this release", "newer"],
  ["backup is incomplete", "broken"], ["backup database", "broken"], ["backup manifest", "broken"], ["backup failed verification", "broken"], ["unsupported schema", "newer"], ["the copy is not sound", "unsound"], ["history is damaged", "damaged"], ["database is damaged", "damaged"], ["cannot open the workspace database", "damaged"],
  ["no workspace found", "missing"], ["there is no former state", "noformer"], ["nothing that can be removed", "noformer"], ["what is left of its history stays", "needed"], ["the disk is full", "full"], ["No space left", "full"], ["no baseline is approved", "noapproval"], [". Approve a state again, or name one", "ended"],
  ["an export holds everything", "nofile"], ["may not be read any more", "withheld"]
];
// Why a state cannot be called settled, as the program says it.
const OPEN = {
  "findings that are not closed": "findings", "statements that are contradicted or in conflict": "wrong", "statements without a full decision": "partial", "imported decisions that were not verified here": "imported", "decisions that expired": "expired",
  "statements without evidence": "unlinked", "statements that agree with a document that decides, not confirmed": "agrees", "statements that nobody classified": "unclassified", "statements without an exact place": "place", "evidence that could not be located": "evidence", "changes that wait for a review": "recheck",
  "differences, figures or dates in documents that nobody reviewed": "differences", "pages with an incomplete review": "pages", "pages that nobody reviewed": "unread", "files of an unknown format that nobody looked at, save them in another one or leave them out with exclude": "format",
  "public names that no document describes": "names", "programs or registries that were not read completely": "programs", "sources without a snapshot": "uncaptured", "sources that could not be read when they were last asked for": "unreachable", "sources with gaps": "gaps",
  "published sites whose last capture is too old": "old", "no statement was decided": "nothing"
};
const DID = ["init", "sources", "snapshot", "extract", "inventory", "link", "pair", "compare", "claims", "audit", "anchor", "watch", "lapse", "review", "classify", "evidence", "accept", "dismiss", "triage", "withdraw", "remove", "group", "fix", "verify", "control", "example", "assist", "judge", "trial", "import", "baseline", "promote", "rollback"];
const KINDS = ["source", "snapshot", "artifact", "region", "coverage", "claim", "occurrence", "selector", "binding", "evidence", "receipt", "decision", "finding", "comparison", "cause", "remediation", "baseline", "packet", "usage", "proposal"];
const QUESTIONS = ["recheck", "rejudge", "undecided", "insufficient", "partial", "comparison", "agrees", "unlinked", "unclassified", "place", "evidence", "undocumented", "unread", "gap", "unseen", "duty"];
const RUNS = { completed: "ok", running: "warn", staged: "warn", failed: "error", cancelled: "off", abandoned: "off" };
const PAGE = 20;

// Small helpers ------------------------------------------------------------------------------------------------------
const put = (root, ...children) => root.append(...children.flat(Infinity).filter((x) => x !== null && x !== undefined && x !== false));
const at = (app, rest = "") => `/project/${app.project}/${rest}`;
const get = async (app, name, given = {}) => { const told = await app.ask(name, { project: app.project, ...given }); return told.command ? told.result : told; };
const run = async (app, name, given, called) => { const told = await app.start(name, { project: app.project, ...given }, { title: app.t(called) }); return told.outcome ? told.outcome.result : told.result; };
// A name or a date inside an Arabic sentence keeps its own order between these two signs.
const apart = (told) => `\u2066${told}\u2069`;
const two = (x) => String(x).padStart(2, "0");
// Dates as the reports write them. A moment stands in the time of this computer, the day of a check in that of the program.
const date = (now) => [now.getFullYear(), two(now.getMonth() + 1), two(now.getDate())].join("-");
const when = (time) => { const now = new Date(time); return apart(`${date(now)} ${two(now.getHours())}:${two(now.getMinutes())}`); };
const day = (time) => apart(time.slice(0, 10));
const size = (app, bytes) => app.size(bytes);
const from = (told) => el("bdi", { dir: sense(told) }, told);
// The program writes this word if nobody gave a name.
const who = (app, name) => (name === "operator" ? app.t("approve.noname") : from(name));
const facts = (...rows) => pairs(rows);
const list = (tone, called, items) => el("div", { class: "care-list", data: { tone } }, el("h2", {}, called), el("ul", {}, items.filter(Boolean).map((x) => el("li", {}, x))));
const foot = (...children) => el("div", { class: "foot care-foot" }, ...children);
const answer = () => el("div", { class: "care-answer", role: "status", tabindex: "-1" });
const words = (app, kind, known, name) => (known.includes(name) ? app.t(`approve.${kind}.${name}`) : name);
const did = (app, change) => words(app, "did", DID, change.operation);

// Something that the person can add at once, so it is no failure.
class Need extends Error {}
function trouble(app, problem) {
  if (problem instanceof Need) return el("p", {}, state("warn", problem.message));
  const known = SAID.find(([said]) => problem.message.includes(said))?.[1];
  const stopped = problem.code === 130, defect = problem.code === 4 || problem.code === undefined;
  return el("div", { class: "card care-trouble" }, state(stopped ? "off" : "error", app.t(stopped ? "approve.stopped" : defect ? "approve.defect" : "approve.refused")), text(app.t(`approve.said.${stopped ? "stopped" : defect ? "defect" : known ?? "other"}`)),
    stopped ? null : el("details", { class: "care-more" }, el("summary", {}, app.t("approve.words")), program(problem.message)));
}
// What a button does. Its result or its failure stands in `box`, and a screen reader is taken there.
const act = (app, box, work) => async (event) => {
  const pressed = event.currentTarget;
  pressed.disabled = true;
  box.replaceChildren();
  try { await work(); } catch (problem) { console.warn(problem); box.replaceChildren(trouble(app, problem)); } finally { pressed.disabled = false; }
  if (box.childElementCount && box.isConnected) { box.focus({ preventScroll: true }); box.scrollIntoView({ block: "nearest" }); }
};
// The one place in which a folder is chosen. `value()` is its whole path. The button opens the folder dialog of the window, if this version has one.
function folderField(app, label, hint, value = "") {
  const node = input(value, { dir: "ltr", spellcheck: false, autocomplete: "off" });
  const pick = app.pick ? button(app.t("approve.folder.pick"), app.attempt(async () => {
    const path = await app.pick({ show: "folders", title: label, path: node.value.trim() });
    if (path) { node.value = path; node.dispatchEvent(new Event("input")); }
    node.focus();
  }), { "aria-label": `${app.t("approve.folder.pick")}: ${label}` }) : null;
  const whole = field(label, node, hint);
  if (pick) { const line = el("div", { class: "k-path" }); node.replaceWith(line); line.append(node, pick); }
  return { node: whole, value: () => node.value.trim(), input: node };
}
const parent = (path) => path.replace(/[\\/][^\\/]*[\\/]?$/, "") + (/^[A-Za-z]:[\\/][^\\/]*[\\/]?$/.test(path) ? "\\" : "");
const last = (path) => path.split(/[\\/]/).filter(Boolean).pop() ?? "";

// Approved states ----------------------------------------------------------------------------------------------------
const TONE = { current: "ok", expired: "warn", superseded: "off", revoked: "off" };
const label = (app, item) => tag(app.t(`approve.label.${item.label}`), { clean: "good", exceptions: "medium", provisional: "high" }[item.label]);
const counts = (app, item) => (item.withheld ? app.t("approve.withheld") : [app.t("approve.figures", { count: app.number(item.open_findings) }), item.unknowns ? app.t("approve.unproven", { count: app.number(item.unknowns) }) : ""].filter(Boolean).join(" · "));
const described = (app, item) => `${when(item.created_at)} · ${item.label === "audit" ? item.frozen_by : item.approved_by}`;

function sorted(items) {
  const states = items.filter((x) => x.label === "audit").reverse();
  const approvals = items.filter((x) => x.label !== "audit").sort((a, b) => (a.created_at < b.created_at ? 1 : a.created_at > b.created_at ? -1 : 0));
  return { states, approvals, counting: approvals.find((x) => x.standing === "current" || x.standing === "expired"), before: approvals.filter((x) => x.standing === "superseded") };
}

function open(app, blockers) {
  if (!blockers.length) return state("ok", app.t("approve.open.none"));
  return el("ul", { class: "care-open" }, blockers.map((x) => el("li", {}, x.reason in OPEN ? app.t(`approve.open.${OPEN[x.reason]}`) : x.reason, ": ", el("strong", {}, app.number(x.count)),
    x.examples?.length && !/^[a-z]+:/.test(x.examples[0]) ? el("span", { class: "muted" }, " · ", x.examples.slice(0, 3).map((e, n) => [n ? " · " : "", from(e)])) : null)));
}

async function approved(root, app, rest) {
  const about = await get(app, "care.about");
  if (about.condition !== "ready") return put(root, title(app.t("approve.title")), card(state("warn", app.t(`approve.form.${about.condition}`)), text(app.t("approve.first.care"))), foot(primary(app.t("approve.care.open"), () => app.go(at(app, "care")))));
  const [part, ident] = [rest.split("/")[0], rest.split("/").slice(1).join("/")];
  const found = sorted((await get(app, "approve.list")).baselines);
  if (part === "freeze") return freezing(root, app, about);
  if (part === "state") return one(root, app, found, ident);
  if (part === "compare") return comparing(root, app, about, found, ident);
  if (part === "back" && found.counting) return back(root, app, found);
  const newest = found.states[0], { counting } = found;
  const settled = newest && counting?.manifest === newest.manifest;
  const steps = [
    ["freeze", !!newest, about.evaluated ? [app.t("approve.step.freeze.do"), () => app.go(at(app, "approve/freeze"))] : [app.t("approve.step.check"), () => app.go(`/project/${app.project}`)]],
    ["approve", !!counting, newest && !settled ? [app.t("approve.step.approve.do"), () => app.go(at(app, `approve/state/${newest.id}`))] : null],
    ["compare", false, counting?.standing === "current" ? [app.t("approve.step.compare.do"), () => app.go(at(app, "approve/compare/approved"))] : null],
  ];
  const next = !newest || counting?.standing === "expired" && settled ? 0 : !counting || counting.standing === "expired" ? 1 : 2;
  put(root, title(app.t("approve.title")), text(app.t("approve.lead")), quote(app.t("approve.sentence"), { class: "care-sentence" }),
    card(head(app.t("approve.now")), counting
      ? [row(label(app, counting), state(TONE[counting.standing], app.t(`approve.standing.${counting.standing}`))),
        facts([app.t("approve.by"), who(app, counting.approved_by)], [app.t("approve.on"), when(counting.created_at)], counting.expires_at && [app.t("approve.ends"), day(counting.expires_at)], counting.reason && [app.t("approve.why"), from(sentence(counting.reason))]),
        row(link(app.t("approve.look"), () => app.go(at(app, `approve/state/${counting.parent}`))), link(app.t(found.before.length ? "approve.back.earlier" : "approve.back"), () => app.go(at(app, "approve/back"))))]
      : muted(app.t(newest ? "approve.now.none" : "approve.now.nothing"))),
    head(app.t("approve.steps")),
    el("ol", { class: "care-steps" }, steps.map(([name, done, go], n) => el("li", { "aria-current": n === next ? "step" : undefined }, el("div", {}, el("strong", {}, app.t(`approve.step.${name}`)), done ? state("ok", app.t("approve.done")) : null, muted(app.t(`approve.step.${name}.about`))), go ? (n === next ? primary : button)(...go) : null))));
  if (!found.states.length) return;
  const rows = el("ul", { class: "care-rows" });
  const show = (items) => rows.append(...items.map((x) => {
    const own = found.approvals.filter((a) => a.manifest === x.manifest);
    return el("li", {}, el("div", {}, el("strong", {}, when(x.created_at)), " ", el("span", { class: "muted" }, who(app, x.frozen_by ?? "")), x.reason ? el("div", {}, from(sentence(x.reason))) : null, el("div", { class: "muted" }, counts(app, x)),
      own.length ? el("div", { class: "row" }, own.map((a) => [label(app, a), state(TONE[a.standing], app.t(`approve.standing.${a.standing}`))])) : null), button(app.t("approve.look"), () => app.go(at(app, `approve/state/${x.id}`)), { "aria-label": `${app.t("approve.look")}: ${when(x.created_at)}` }));
  }));
  show(found.states.slice(0, PAGE));
  put(root, head(app.t("approve.states")), muted(app.t("approve.states.about")), rows);
  if (found.states.length > PAGE) { const more = link(app.t("approve.all", { count: app.number(found.states.length) }), () => { more.remove(); show(found.states.slice(PAGE)); }); put(root, more); }
}

function freezing(root, app, about) {
  const box = answer(), reason = el("textarea", { rows: 2, maxlength: 1000, dir: "auto" });
  put(root, title(app.t("approve.freeze")));
  if (!about.evaluated) return put(root, muted(app.t("approve.said.nothing")), foot(button(app.t("approve.goback"), () => app.go(at(app, "approve"))), primary(app.t("approve.step.check"), () => app.go(`/project/${app.project}`))));
  const freeze = primary(app.t("approve.freeze.do"), act(app, box, async () => {
    const done = await run(app, "approve.freeze", { reason: reason.value }, "approve.freeze.busy");
    box.replaceChildren(card(state("ok", app.t(done.created ? "approve.freeze.done" : "approve.freeze.same")), head(app.t("approve.open")), open(app, done.blockers), text(app.t(done.blockers.length ? "approve.open.some" : "approve.open.fine")),
      row(primary(app.t("approve.step.approve.do"), () => app.go(at(app, `approve/state/${done.baseline.id}`))))));
    freeze.remove();
  }));
  put(root, text(app.t("approve.freeze.about", { day: day(about.evaluated) })), muted(app.t("approve.freeze.current")),
    el("div", { class: "care-two" }, list("ok", app.t("approve.happens"), [app.t("approve.freeze.yes.1"), app.t("approve.freeze.yes.2")]), list("off", app.t("approve.happensnot"), [app.t("approve.freeze.no.1"), app.t("approve.freeze.no.2"), app.t("approve.freeze.no.3")])),
    field(app.t("approve.freeze.reason"), reason, app.t("approve.freeze.reason.hint")), box, foot(button(app.t("approve.goback"), () => app.go(at(app, "approve"))), freeze));
}

function one(root, app, found, ident) {
  const asked = [...found.states, ...found.approvals].find((x) => x.id === ident);
  const item = asked && found.states.find((x) => x.manifest === asked.manifest);
  if (!item) return put(root, title(app.t("approve.state.none")), foot(button(app.t("approve.goback"), () => app.go(at(app, "approve")))));
  const own = found.approvals.filter((x) => x.manifest === item.manifest), checked = answer();
  put(root, title(app.t("approve.state", { date: when(item.created_at) })),
    facts([app.t("approve.frozenby"), who(app, item.frozen_by ?? "")], item.reason && [app.t("approve.why"), from(sentence(item.reason))], [app.t("approve.reference"), code(item.id)]),
    own.length ? card(head(app.t("approve.approvals")), own.map((x) => el("div", { class: "care-approval" }, row(label(app, x), state(TONE[x.standing], app.t(`approve.standing.${x.standing}`)), el("span", { class: "muted" }, from(described(app, x)))),
      x.expires_at ? muted(app.t("approve.until.day", { day: day(x.expires_at) })) : null, x.revoked_at ? el("p", { class: "muted" }, app.t("approve.taken", { date: when(x.revoked_at) }), " ", who(app, x.revoked_by), ": ", from(sentence(x.reason))) : x.reason ? el("p", {}, from(sentence(x.reason))) : null,
      x.left_open?.length ? [muted(app.t("approve.leftopen")), open(app, x.left_open)] : null))) : null,
    row(button(app.t("approve.verify"), act(app, checked, async () => {
      const done = await run(app, "approve.verify", { id: item.id }, "approve.verify.busy");
      const wrong = [...done.problems, ...done.changed];
      checked.replaceChildren(card(state(done.verified ? "ok" : "error", app.t(done.verified ? "approve.verify.ok" : "approve.verify.bad")), wrong.length ? [text(app.t("approve.verify.do")), el("ul", { dir: "ltr" }, wrong.slice(0, PAGE).map((x) => el("li", {}, code(x)))), wrong.length > PAGE ? muted(app.t("approve.more", { count: app.number(wrong.length - PAGE) })) : null] : null,
        done.problems.length ? null : [head(app.t("approve.open")), open(app, done.blockers)]));
    })), button(app.t("approve.step.compare.do"), () => app.go(at(app, `approve/compare/${item.id}`)))), checked);
  approving(root, app, item);
}

function approving(root, app, item) {
  const box = answer(), self = item.frozen_by === app.person;
  const who = input(self ? "" : app.person, { autocomplete: "off", dir: "auto", maxlength: 200 }), until = input("", { type: "date", min: new Date().toISOString().slice(0, 10) }), reason = el("textarea", { rows: 2, maxlength: 1000, dir: "auto" });
  const ends = field(app.t("approve.until"), until, app.t("approve.until.hint"));
  let chosen = "clean";
  const labels = el("fieldset", { class: "care-choices" }, el("legend", {}, app.t("approve.label")), ["clean", "exceptions", "provisional"].map((x) => {
    const pick = el("input", { type: "radio", name: "label", value: x, checked: x === chosen, on: { change: () => { chosen = x; ends.hidden = x === "clean"; } } });
    return el("label", {}, pick, el("span", {}, el("strong", {}, app.t(`approve.label.${x}`)), el("span", { class: "muted" }, app.t(`approve.label.${x}.about`))));
  }));
  ends.hidden = true;
  const approve = primary(app.t("approve.approve.do"), act(app, box, async () => {
    if (!who.value.trim()) { who.focus(); throw new Need(app.t("approve.who.missing")); }
    const done = await run(app, "approve.promote", { id: item.id, approver: who.value.trim(), label: chosen, reason: reason.value, ...(chosen !== "clean" && until.value ? { until: `${until.value}T23:59:59Z` } : {}) }, "approve.approve.busy");
    if (!done.promoted) return box.replaceChildren(card(state("warn", app.t("approve.approve.refused")), text(app.t(`approve.approve.refused.${chosen}`)), open(app, done.blockers), text(app.t("approve.approve.refused.do")),
      row(button(app.t("approve.review.open"), () => app.go(at(app, "review"))), button(app.t("approve.correct.open"), () => app.go(at(app, "correct"))))));
    app.go(at(app, "approve"));
    app.say(app.t("approve.approve.done"));
  }));
  put(root, el("section", { class: "care-form" }, head(app.t("approve.approve")), text(app.t("approve.approve.about")), self ? card(state("warn", app.t("approve.self")), text(app.t("approve.self.do"))) : null,
    field(app.t("approve.who"), who, app.t("approve.who.hint")), labels, ends, field(app.t("approve.reason"), reason, app.t("approve.reason.hint")),
    el("div", { class: "care-two" }, list("ok", app.t("approve.happens"), [app.t("approve.approve.yes.1"), app.t("approve.approve.yes.2"), app.t("approve.approve.yes.3")]), list("off", app.t("approve.happensnot"), [app.t("approve.approve.no.1"), app.t("approve.approve.no.2")])),
    box, foot(button(app.t("approve.goback"), () => app.go(at(app, "approve"))), approve)));
}

async function comparing(root, app, about, found, ident) {
  const box = answer();
  const choices = [...(found.counting?.standing === "current" ? [["approved", app.t("approve.compare.approved", { date: when(found.counting.created_at) })]] : []), ...found.states.map((x) => [x.id, app.t("approve.state", { date: when(x.created_at) })])];
  put(root, title(app.t("approve.compare")), text(app.t("approve.compare.about")));
  if (!choices.length || !about.evaluated) return put(root, muted(app.t(choices.length ? "approve.said.nothing" : "approve.now.nothing")), foot(button(app.t("approve.goback"), () => app.go(at(app, "approve")))));
  const chosen = select(choices, choices.some(([x]) => x === ident) ? ident : choices[0][0]);
  const compare = primary(app.t("approve.compare.do"), act(app, box, async () => { box.replaceChildren(...difference(app, await run(app, "approve.compare", { earlier: chosen.value }, "approve.compare.busy"))); }));
  put(root, field(app.t("approve.compare.with"), chosen), el("p", { class: "muted" }, app.t("approve.compare.present", { day: day(about.evaluated) }), " ", link(app.t("approve.step.check"), () => app.go(`/project/${app.project}`))), box, foot(button(app.t("approve.goback"), () => app.go(at(app, "approve"))), compare));
  if (ident) compare.click();
}

function difference(app, done) {
  const total = (name) => done[name].length + (done.more?.[name] ?? 0);
  const moved = ["new", "changed", "settled", "questions"].some(total);
  const place = (x) => el("li", {}, el("bdi", {}, `${x.file}${x.line ? `:${x.line}` : ""}`));
  const mistakes = (name) => done[name].map((x) => el("li", {}, row(tag(app.t(`approve.severity.${x.severity}`), x.severity.toLowerCase()), el("span", { class: "muted" }, app.t(`approve.since.${x.since ?? "none"}`))), quote(x.title), x.places.length ? el("ul", { class: "muted" }, x.places.slice(0, 3).map(place), x.places.length > 3 ? el("li", {}, app.t("approve.more", { count: app.number(x.places.length - 3) })) : null) : null));
  const part = (name, rows) => (total(name) ? el("details", { class: "care-more", open: name === "new" }, el("summary", {}, app.t(`approve.compare.${name}`), " ", el("span", {}, app.number(total(name)))), el("ul", { class: "care-found" }, rows), done.more?.[name] ? muted(app.t("approve.more", { count: app.number(done.more[name]) })) : null) : null);
  const same = Object.values(done.existing).reduce((a, b) => a + b, 0);
  return [card(state(total("new") ? "error" : moved ? "warn" : "ok", app.t(total("new") ? "approve.compare.worse" : moved ? "approve.compare.moved" : "approve.compare.same")),
    muted(app.t("approve.compare.range", { earlier: when(done.earlier.created_at), later: day(done.later.moment) })), done.earlier.complete ? null : text(app.t("approve.compare.gaps")), done.earlier.unread ? text(app.t("approve.compare.unread", { count: app.number(done.earlier.unread) })) : null,
    part("new", mistakes("new")), part("changed", mistakes("changed")), part("questions", done.questions.map((x) => el("li", {}, el("strong", {}, words(app, "question", QUESTIONS, x.kind)), x.text ? quote(x.text) : null, x.file ? el("ul", { class: "muted" }, place(x)) : null))), part("settled", mistakes("settled")),
    same ? muted(app.t("approve.compare.existing", { count: app.number(same) })) : null, ["passed", "failed", "undecided"].includes(done.gate.state) ? row(state({ passed: "ok", failed: "error", undecided: "warn" }[done.gate.state], app.t(`approve.gate.${done.gate.state}`))) : null,
    muted(app.t("approve.compare.limits")), moved ? row(button(app.t("approve.review.open"), () => app.go(at(app, "review"))), button(app.t("approve.correct.open"), () => app.go(at(app, "correct")))) : null)];
}

function back(root, app, found) {
  const box = answer(), reason = el("textarea", { rows: 2, maxlength: 1000, dir: "auto" }), { counting, before } = found;
  const target = select(before.map((x) => [x.id, `${app.t(`approve.label.${x.label}`)} · ${described(app, x)}`]), before[0]?.id);
  const take = primary(app.t("approve.back.do"), act(app, box, async () => {
    if (!reason.value.trim()) { reason.focus(); throw new Need(app.t("approve.reason.missing")); }
    if (!await confirm(app.t("approve.back.ask"), [el("p", {}, from(`${app.t(`approve.label.${counting.label}`)} · ${described(app, counting)}`)), text(app.t(before.length ? "approve.back.then" : "approve.back.none")), before.length ? el("p", {}, from(target.selectedOptions[0].textContent)) : null, muted(app.t("approve.back.undo"))].filter(Boolean), app.t("approve.back.do"), app.t("approve.cancel"))) return;
    const done = await run(app, "approve.rollback", { reason: reason.value, ...(before.length ? { id: target.value } : {}) }, "approve.back.busy");
    app.go(at(app, "approve"));
    app.say(app.t(done.problems.length ? "approve.back.broken" : "approve.back.done"), done.problems.length ? "warn" : "ok");
  }));
  put(root, title(app.t(before.length ? "approve.back.earlier" : "approve.back")), text(app.t("approve.back.about")), facts([app.t("approve.now"), from(described(app, counting))]),
    before.length ? field(app.t("approve.back.to"), target) : text(app.t("approve.back.none")),
    el("div", { class: "care-two" }, list("ok", app.t("approve.happens"), [app.t("approve.back.yes.1"), app.t("approve.back.yes.2")]), list("off", app.t("approve.happensnot"), [app.t("approve.back.no.1"), app.t("approve.back.no.2")])),
    field(app.t("approve.reason.needed"), reason), box, foot(button(app.t("approve.goback"), () => app.go(at(app, "approve"))), take));
}

// Care of the project ------------------------------------------------------------------------------------------------
async function care(root, app, rest) {
  const [part, ident] = [rest.split("/")[0], rest.split("/").slice(1).join("/")];
  let about;
  try { about = await get(app, "care.about"); } catch (problem) {
    console.warn(problem);
    if (SAID.some(([said, name]) => name === "busy" && problem.message.includes(said))) return put(root, title(app.t("approve.care")), trouble(app, problem), foot(primary(app.t("app.again"), () => app.go(at(app, "care")))));
    return put(root, title(app.t("approve.care")), card(state("error", app.t("approve.file")), text(app.t("approve.file.about")), text(app.t("approve.file.do")), program(problem.message)),
      foot(button(app.t("approve.projects"), () => app.go("/")), primary(app.t("app.again"), () => app.go(at(app, "care")))));
  }
  if (part === "backup") return backup(root, app, about);
  if (part === "look") return looking(root, app, about);
  if (part === "exchange") return exchange(root, app, about);
  if (part === "restore") return restoring(root, app, about);
  if (part === "clean") return cleaning(root, app, about);
  if (part === "history") return ident ? change(root, app, ident) : history(root, app);
  if (part === "runs") return ident ? single(root, app, ident) : runs(root, app);
  const box = answer(), ready = about.condition === "ready";
  const form = el("div", {}, state({ ready: "ok", missing: "warn", older: "warn", newer: "warn" }[about.condition] ?? "error", app.t(`approve.form.${about.condition}`)));
  put(root, title(app.t("approve.care")), text(app.t("approve.care.lead")), card(form,
    facts([app.t("approve.place"), code(place(about))], [app.t("approve.size"), size(app, about.bytes.database + about.bytes.content)], about.last && [app.t("approve.lastchange"), [when(about.last.time), " · ", who(app, about.last.actor), " · ", did(app, about.last)]],
      [app.t("approve.lastbackup"), about.backup ? [when(about.backup.at), about.backup.there ? null : [" · ", state("warn", app.t("approve.backup.gone"))], el("div", {}, code(about.backup.folder)),
        ready && about.last.number > about.backup.events ? el("div", {}, app.t("approve.since.backup", { count: app.number(about.last.number - about.backup.events) })) : null] : app.t("approve.backup.never")])));
  if (!ready) return hurt(root, app, about, box);
  const check = button(app.t("approve.check.do"), act(app, box, async () => { await checked(app, box, form, about); }));
  const freed = about.needless.reduce((a, x) => a + x.bytes, 0);
  const place_ = (name, does) => card(head(app.t(`approve.${name}`)), text(app.t(`approve.${name}.about`)), does);
  put(root, el("div", { class: "care-cards" },
    place_("backup", row(primary(app.t("approve.backup.do"), () => app.go(at(app, "care/backup")), { class: "primary care-save" }), link(app.t("approve.look.title"), () => app.go(at(app, "care/look"))))),
    place_("exchange", button(app.t("approve.exchange.open"), () => app.go(at(app, "care/exchange")))),
    place_("restore", button(app.t("approve.restore.open"), () => app.go(at(app, "care/restore")))),
    place_("check", check),
    place_("clean", about.needless.length ? button(app.t("approve.clean.open", { size: size(app, freed) }), () => app.go(at(app, "care/clean"))) : muted(app.t("approve.clean.none"))),
    place_("history", row(button(app.t("approve.history.open"), () => app.go(at(app, "care/history"))), link(app.t("approve.runs.open"), () => app.go(at(app, "care/runs"))))),
    card(head(app.t("approve.format")), text(app.t("approve.format.current", { number: about.format })))), box);
}
const place = (about) => [about.project_folder, about.folder].join(about.project_folder.includes("\\") ? "\\" : "/");

// The state cannot be used as it is. What happened, what is not affected, and the safe way.
function hurt(root, app, about, box) {
  const missing = about.condition === "missing";
  const anew = link(app.t(missing ? "approve.begin" : "approve.anew"), act(app, box, async () => {
    if (!await confirm(app.t(missing ? "approve.begin.ask" : "approve.anew.ask"), [text(app.t("approve.anew.what")), missing ? null : [text(app.t("approve.anew.kept")), el("p", {}, code(`${about.folder}-before-restore-…`))], missing ? null : muted(app.t("approve.anew.undo"))].flat().filter(Boolean), app.t(missing ? "approve.begin.do" : "approve.anew.do"), app.t("approve.cancel"))) return;
    await run(app, "care.anew", {}, "approve.anew.busy");
    app.go(at(app, "care"));
    app.say(app.t(missing ? "approve.begin.done" : "approve.anew.done"));
  }));
  if (about.condition === "older") {
    const upgrade = primary(app.t("approve.upgrade.do"), act(app, box, async () => {
      const done = `before-format-${about.format + 1}`;
      if (!await confirm(app.t("approve.upgrade.ask"), [text(app.t("approve.upgrade.what", { old: about.format, new: about.current })), text(app.t("approve.upgrade.saved")), el("p", {}, code(`${about.folder}/backups/${done}….sqlite3`)), muted(app.t("approve.upgrade.undo"))], app.t("approve.upgrade.do"), app.t("approve.cancel"))) return;
      const told = await run(app, "care.upgrade", {}, "approve.upgrade.busy");
      app.go(at(app, "care"));
      app.say(app.t("approve.upgrade.done", { file: apart(told.backup) }));
    }));
    return put(root, card(head(app.t("approve.upgrade")), text(app.t("approve.upgrade.about")), el("div", { class: "care-two" }, list("ok", app.t("approve.happens"), [app.t("approve.upgrade.yes.1"), app.t("approve.upgrade.yes.2")]), list("off", app.t("approve.happensnot"), [app.t("approve.upgrade.no.1"), app.t("approve.upgrade.no.2")])), box), foot(upgrade));
  }
  put(root, card(text(app.t(`approve.form.${about.condition}.about`)), about.detail ? el("details", { class: "care-more" }, el("summary", {}, app.t("approve.words")), program(about.detail)) : null));
  if (about.condition === "newer") return;
  const former = about.needless.filter((x) => x.kind === "former");
  put(root, head(app.t("approve.safe")), el("ol", { class: "care-steps" },
    missing ? null : el("li", {}, el("div", {}, el("strong", {}, app.t("approve.safe.keep")), muted(app.t("approve.safe.keep.about")))),
    el("li", { "aria-current": "step" }, el("div", {}, el("strong", {}, app.t("approve.safe.restore")), muted(app.t("approve.safe.restore.about"))), primary(app.t("approve.restore.open"), () => app.go(at(app, "care/restore")))),
    former.length ? el("li", {}, el("div", {}, el("strong", {}, app.t("approve.safe.former")), muted(app.t("approve.safe.former.about"))), button(app.t("approve.clean.look"), () => app.go(at(app, "care/clean")))) : null,
    el("li", {}, el("div", {}, el("strong", {}, app.t(missing ? "approve.safe.begin" : "approve.safe.anew")), muted(app.t(missing ? "approve.safe.begin.about" : "approve.safe.anew.about"))), anew)), box);
}

async function checked(app, box, form, about, before = []) {
  const done = await run(app, "care.check", {}, "approve.check.busy"), good = !done.problems.length;
  form.replaceChildren(state(good ? "ok" : "error", app.t(good ? "approve.form.ready" : "approve.form.altered")));
  form.closest(".content").querySelector(".care-save").classList.toggle("primary", good); // Nobody can save what is damaged, so the next step is another one.
  box.replaceChildren(...before, good ? card(state("ok", app.t("approve.check.ok")), text(app.t("approve.check.ok.about", { events: app.number(done.events) }))) : mending(app, box, form, about, done));
}
function mending(app, box, form, about, done) {
  const next = (name) => (done.advice[0] === name ? primary : button);
  const rebuild = next("rebuild")(app.t("approve.rebuild.do"), act(app, box, async () => { await run(app, "care.rebuild", {}, "approve.rebuild.busy"); await checked(app, box, form, about); }));
  const saved = folderField(app, app.t("approve.repair.from"), app.t("approve.repair.hint"), about.backup?.folder ?? "");
  const repair = next("repair")(app.t("approve.repair.do"), act(app, box, async () => {
    const told = await run(app, "care.repair", { backup: saved.value() }, "approve.repair.busy");
    await checked(app, box, form, about, [card(state(told.left.length ? "warn" : "ok", app.t("approve.repair.done", { count: app.number(told.repaired) })), told.left.length ? text(app.t("approve.repair.left", { count: app.number(told.left.length) })) : null)]);
  }));
  const ways = { rebuild: () => rebuild, repair: () => [saved.node, repair], restore: () => next("restore")(app.t("approve.restore.open"), () => app.go(at(app, "care/restore"))) };
  return card(state("error", app.t("approve.check.bad", { count: app.number(done.problems.length) })), text(app.t("approve.check.bad.about")), done.advice.map((x) => el("div", { class: "care-way" }, el("h3", {}, app.t(`approve.advice.${x}`)), text(app.t(`approve.advice.${x}.about`)), ways[x]())),
    el("details", { class: "care-more" }, el("summary", {}, app.t("approve.words")), el("ul", { dir: "ltr", lang: "en" }, done.problems.slice(0, 50).map((x) => el("li", {}, code(x)))), done.problems.length > 50 ? muted(app.t("approve.more", { count: app.number(done.problems.length - 50) })) : null));
}

const contents = (app, found) => facts([app.t("approve.saved.at"), found.created_at ? when(found.created_at) : "?"], [app.t("approve.saved.project"), from(found.project ?? "?")], [app.t("approve.saved.events"), app.number(found.events ?? 0)], [app.t("approve.saved.files"), app.number(found.blobs)], [app.t("approve.size"), size(app, found.bytes)],
  found.since === null || found.since === undefined ? null : [app.t("approve.saved.since"), app.number(found.since)]);

function backup(root, app, about) {
  const box = answer(), folder = folderField(app, app.t("approve.backup.folder"), app.t("approve.backup.folder.hint"), about.backup ? parent(about.backup.folder) : "");
  const name = input(`${about.project}-${date(new Date())}`, { dir: "ltr", spellcheck: false, maxlength: 120 });
  const make = primary(app.t("approve.backup.do"), act(app, box, async () => {
    const done = await run(app, "care.backup", { folder: folder.value(), name: name.value }, "approve.backup.busy");
    box.replaceChildren(card(state("ok", app.t("approve.backup.done")), el("p", {}, code(done.folder)), contents(app, done.looked), done.saved.unlooked ? [state("warn", app.t("approve.backup.unlooked")), text(app.t("approve.backup.unlooked.about"))] : null, text(app.t("approve.backup.next"))));
    make.remove();
  }));
  put(root, title(app.t("approve.backup")), text(app.t("approve.backup.lead")));
  if (about.condition !== "ready") return put(root, card(state("warn", app.t(`approve.form.${about.condition}`)), text(app.t("approve.first.care"))), foot(primary(app.t("approve.care.open"), () => app.go(at(app, "care")))));
  put(root, el("div", { class: "care-two" }, list("ok", app.t("approve.backup.holds"), [app.t("approve.backup.yes.1"), app.t("approve.backup.yes.2"), app.t("approve.backup.yes.3")]), list("off", app.t("approve.backup.holdsnot"), [app.t("approve.backup.no.1"), app.t("approve.backup.no.2")])),
    facts([app.t("approve.backup.size"), app.t("approve.backup.most", { size: size(app, about.bytes.database + about.bytes.content) })]), folder.node, field(app.t("approve.backup.name"), name, app.t("approve.backup.name.hint")), box, foot(button(app.t("approve.goback"), () => app.go(at(app, "care"))), make));
}

function exchange(root, app, about) {
  const box = answer(), folder = folderField(app, app.t("approve.backup.folder"), app.t("approve.backup.folder.hint")), name = input(`${about.project}-${date(new Date())}`, { dir: "ltr", spellcheck: false, maxlength: 116 });
  const make = primary(app.t("approve.exchange.do"), act(app, box, async () => {
    const done = await run(app, "care.exchange", { folder: folder.value(), name: name.value }, "approve.exchange.busy");
    box.replaceChildren(card(state("ok", app.t("approve.exchange.done")), el("p", {}, code(done.file)), facts([app.t("approve.exchange.events"), app.number(done.exported.events)], [app.t("approve.exchange.files"), app.number(done.exported.content)]), head(app.t("approve.exchange.there")), el("ol", {}, [1, 2, 3, 4].map((n) => el("li", {}, app.t(`approve.exchange.there.${n}`))))));
    make.remove();
  }));
  put(root, title(app.t("approve.exchange")), text(app.t("approve.exchange.which")));
  if (about.condition !== "ready") return put(root, card(state("warn", app.t(`approve.form.${about.condition}`)), text(app.t("approve.first.care"))), foot(primary(app.t("approve.care.open"), () => app.go(at(app, "care")))));
  put(root, el("div", { class: "care-two" }, list("ok", app.t("approve.exchange.holds"), [app.t("approve.backup.yes.1"), app.t("approve.backup.yes.2"), app.t("approve.exchange.yes")]), list("off", app.t("approve.exchange.holdsnot"), [app.t("approve.backup.no.1"), app.t("approve.exchange.no")])),
    folder.node, field(app.t("approve.exchange.name"), name, app.t("approve.exchange.name.hint")), box, foot(button(app.t("approve.goback"), () => app.go(at(app, "care"))), make));
}

function looking(root, app, about) {
  const box = answer(), folder = folderField(app, app.t("approve.backup.which"), app.t("approve.backup.which.hint"), about.backup?.folder ?? "");
  put(root, title(app.t("approve.look.title")), text(app.t("approve.look.about")), folder.node, box, foot(button(app.t("approve.goback"), () => app.go(at(app, "care"))), primary(app.t("approve.look.do"), act(app, box, async () => { box.replaceChildren(seen(app, await run(app, "care.look", { backup: folder.value() }, "approve.look.busy"))); }))));
}
const seen = (app, found) => card(state(found.problems.length ? "error" : "ok", app.t(!found.own ? "approve.said.foreign" : found.problems.length ? "approve.saved.bad" : "approve.saved.ok")), contents(app, found),
  found.problems.length ? el("details", { class: "care-more" }, el("summary", {}, app.t("approve.words")), el("ul", { dir: "ltr", lang: "en" }, found.problems.slice(0, 50).map((x) => el("li", {}, code(x))))) : null);

// Three steps, one after the other: look at the backup, try it elsewhere, and only then use it.
function restoring(root, app, about) {
  const box = answer(), tried = answer(), used = answer();
  const folder = folderField(app, app.t("approve.backup.which"), app.t("approve.backup.which.hint"), about.backup?.folder ?? "");
  const step = (n, name, ...children) => el("section", { class: "card care-step" }, el("h2", {}, app.t("approve.step.number", { number: app.number(n) }), " ", app.t(name)), ...children);
  const trial = el("div"), use = el("div");
  let source = "";
  folder.input.addEventListener("input", () => { look.classList.add("primary"); for (const x of [box, trial, tried, use, used]) x.replaceChildren(); });
  const look = primary(app.t("approve.look.do"), act(app, box, async () => {
    for (const x of [trial, tried, use, used]) x.replaceChildren();
    look.classList.add("primary");
    source = folder.value();
    const found = await run(app, "care.look", { backup: source }, "approve.look.busy");
    box.replaceChildren(seen(app, found));
    if (found.problems.length) return;
    look.classList.remove("primary");
    const to = folderField(app, app.t("approve.trial.folder"), app.t("approve.trial.folder.hint"), parent(source)), name = input(`${last(source)}-trial`, { dir: "ltr", spellcheck: false, maxlength: 120 });
    const attempt = primary(app.t("approve.trial.do"), act(app, tried, async () => {
      use.replaceChildren(); used.replaceChildren(); attempt.classList.add("primary");
      const done = await run(app, "care.trial", { backup: source, folder: to.value(), name: name.value }, "approve.trial.busy");
      const good = !done.checked.problems.length;
      tried.replaceChildren(card(state(good ? "ok" : "error", app.t(good ? "approve.trial.ok" : "approve.trial.bad")), facts([app.t("approve.saved.events"), app.number(done.checked.events)], [app.t("approve.place"), code(done.folder)]), muted(app.t("approve.trial.left"))));
      if (!good) return;
      attempt.classList.remove("primary");
      use.replaceChildren(using(found));
    }));
    trial.replaceChildren(step(2, "approve.trial", text(app.t("approve.trial.about")), to.node, field(app.t("approve.backup.name"), name), attempt, tried));
  }));
  const using = (found) => step(3, "approve.use", text(app.t("approve.use.about")), el("div", { class: "care-two" }, list("ok", app.t("approve.happens"), [app.t("approve.use.yes.1"), about.condition === "missing" ? null : app.t("approve.use.yes.2"), found.since === 0 ? null : app.t("approve.use.later", { time: when(found.created_at) })]),
    list("off", app.t("approve.happensnot"), [app.t("approve.use.no.1"), app.t("approve.use.no.2")])), primary(app.t("approve.use.do"), act(app, used, async () => {
    const missing = about.condition === "missing";
    if (!await confirm(app.t("approve.use.ask"), [facts([app.t("approve.saved.at"), when(found.created_at)], [app.t("approve.place"), code(place(about))]), text(app.t(missing ? "approve.use.none" : "approve.use.kept")), missing ? null : el("p", {}, code(`${about.folder}-before-restore-…`)),
      found.since ? text(app.t("approve.use.lost", { count: app.number(found.since) })) : null, muted(app.t(missing ? "approve.use.undo.none" : "approve.use.undo"))].flat().filter(Boolean), app.t("approve.use.do"), app.t("approve.cancel"))) return;
    const done = await run(app, "care.restore", { backup: source }, "approve.use.busy");
    app.go(at(app, "care"));
    app.say([app.t(done.aside ? "approve.use.done.kept" : "approve.use.done", { name: apart(done.aside ?? "") }), found.since === 0 ? "" : app.t("approve.use.again")].filter(Boolean).join(" "));
  })), used);
  put(root, title(app.t("approve.restore")), text(app.t("approve.restore.lead")), step(1, "approve.look.title", folder.node, look, box), trial, use, foot(button(app.t("approve.goback"), () => app.go(at(app, "care")))));
}

function cleaning(root, app, about) {
  const box = answer(), chosen = new Set(), lost = ["missing", "damaged"].includes(about.condition), needed = (x) => lost && ["former", "database"].includes(x.kind); // The program removes none of these as long as nothing took their place.
  put(root, title(app.t("approve.clean")), text(app.t(lost ? "approve.clean.lost" : "approve.clean.lead")));
  if (!about.needless.length) return put(root, muted(app.t("approve.clean.none")), foot(button(app.t("approve.goback"), () => app.go(at(app, "care")))));
  const remove = primary(app.t("approve.clean.do"), act(app, box, async () => {
    if (!chosen.size) throw new Need(app.t("approve.clean.choose"));
    const items = about.needless.filter((x) => chosen.has(x.name));
    if (!await confirm(app.t("approve.clean.ask"), [el("ul", {}, items.map((x) => el("li", {}, code(x.name), " ", size(app, x.bytes), el("div", { class: "muted" }, app.t(`approve.needless.${x.kind}.cost`))))), el("p", {}, state("warn", app.t("approve.clean.undo")))], app.t("approve.clean.do"), app.t("approve.cancel"))) return;
    const done = await run(app, "care.tidy", { names: [...chosen] }, "approve.clean.busy");
    app.go(at(app, "care"));
    app.say(app.t(done.left.length ? "approve.clean.left" : "approve.clean.done", { size: size(app, done.bytes), count: app.number(done.left.length) }), done.left.length ? "warn" : "ok");
  }));
  const again = (item) => link(app.t("approve.swap"), act(app, box, async () => {
    if (!await confirm(app.t("approve.swap.ask"), [el("p", {}, code(item.name)), text(app.t(about.condition === "missing" ? "approve.swap.alone" : "approve.swap.what")), about.condition === "missing" ? null : muted(app.t("approve.swap.undo"))], app.t("approve.swap.do"), app.t("approve.cancel"))) return;
    const done = await run(app, "care.swap", { name: item.name }, "approve.swap.busy");
    app.go(at(app, "care"));
    app.say(done.aside ? app.t("approve.swap.done", { name: apart(done.aside) }) : app.t("approve.swap.back"));
  }));
  put(root, el("ul", { class: "care-rows" }, about.needless.map((x) => el("li", {}, el(needed(x) ? "div" : "label", {}, needed(x) ? null : el("input", { type: "checkbox", on: { change: (e) => { if (e.target.checked) chosen.add(x.name); else chosen.delete(x.name); } } }), el("span", {}, el("strong", {}, app.t(`approve.needless.${x.kind}`)), " ", size(app, x.bytes), " · ", when(x.made_at), el("span", { class: "care-name" }, code(x.name)), el("span", { class: "muted" }, app.t(`approve.needless.${x.kind}.${needed(x) ? "needed" : "cost"}`)))),
    x.kind === "former" ? again(x) : null))), box, foot(button(app.t("approve.goback"), () => app.go(at(app, "care"))), about.needless.every(needed) ? null : remove));
}

// What happened ------------------------------------------------------------------------------------------------------
const parts = (app, here) => tabs(app.t("approve.history"), ["history", "runs"].map((x) => [app.t(`approve.${x}.tab`), at(app, `care/${x}`), x === here]));

async function paged(root, app, here, about, ask, item) {
  const rows = el("ul", { class: "care-rows" }), end = el("div", { class: "row" });
  put(root, title(app.t(`approve.${here}.title`)), parts(app, here), text(app.t(about)), rows, end, foot(button(app.t("approve.goback"), () => app.go(at(app, "care")))));
  const more = async (before) => {
    const { items, next } = await ask(before);
    const first = items.map(item);
    rows.append(...first);
    if (before && first.length) first[0].querySelector("a")?.focus();
    end.replaceChildren(next ? button(app.t("approve.earlier"), app.attempt(() => more(next))) : muted(app.t(rows.childElementCount ? "approve.beginning" : `approve.${here}.none`)));
  };
  await more(undefined);
}

const history = (root, app) => paged(root, app, "history", "approve.history.lead", async (before) => { const told = await get(app, "care.history", { limit: PAGE, ...(before ? { before } : {}) }); return { items: told.changes, next: told.next }; }, (x) => entry(app, x));
const entry = (app, x) => el("li", {}, el("div", {}, el("a", { href: `#${at(app, `care/history/${x.number}`)}` }, el("strong", {}, did(app, x))), " ", el("span", { class: "muted" }, when(x.time), " · ", who(app, x.actor)), x.reason ? el("div", {}, from(sentence(x.reason))) : null), el("span", { class: "muted" }, app.t("approve.number", { number: app.number(x.number) })));

async function change(root, app, ident) {
  const told = await get(app, "care.change", { number: Number(ident) }), { change: x } = told;
  put(root, title(did(app, x)), facts([app.t("approve.changed.when"), when(x.time)], [app.t("approve.changed.who"), who(app, x.actor)], x.reason && [app.t("approve.why"), from(sentence(x.reason))], [app.t("approve.changed.number"), app.number(x.number)]), head(app.t("approve.changed.what")),
    told.records.length ? el("ul", { class: "care-rows" }, [...new Set(told.records.map((r) => r.kind))].map((kind) => {
      const own = told.records.filter((r) => r.kind === kind), named = own.filter((r) => r.title !== r.ref.split("@")[0]).map((r) => r.title);
      return el("li", {}, el("div", {}, words(app, "kind", KINDS, kind), ": ", el("strong", {}, app.number(own.length)), named.length ? el("ul", { class: "care-open" }, named.map((x) => el("li", {}, from(x)))) : null));
    })) : muted(app.t("approve.changed.nothing")),
    told.more ? muted(app.t("approve.more", { count: app.number(told.more) })) : null, foot(button(app.t("approve.goback"), () => app.go(at(app, "care/history")))));
}

const runs = (root, app) => paged(root, app, "runs", "approve.runs.lead", async (before) => { const told = await get(app, "care.runs", { limit: PAGE, ...(before ? { before } : {}) }); return { items: told.runs, next: told.next }; }, (x) => el("li", {}, el("div", {}, el("a", { href: `#${at(app, `care/runs/${x.id}`)}` }, el("strong", {}, did(app, x))), " ", el("span", { class: "muted" }, when(x.started_at))), state(RUNS[x.status], app.t(`approve.run.${x.status}`))));

async function single(root, app, ident) {
  const told = await get(app, "care.run", { id: ident }), { run: x } = told;
  put(root, title(did(app, x)), row(state(RUNS[x.status], app.t(`approve.run.${x.status}`))), ["running", "staged"].includes(x.status) ? text(app.t("approve.run.goon")) : null,
    facts([app.t("approve.run.began"), when(x.started_at)], x.finished_at && [app.t("approve.run.ended"), when(x.finished_at)], x.moment && [app.t("approve.run.moment"), day(x.moment)], typeof x.answers === "number" && [app.t("approve.run.answers"), app.number(x.answers)], x.attempt > 1 && [app.t("approve.run.attempt"), app.number(x.attempt)], [app.t("approve.run.engine"), code(x.engine)], [app.t("approve.reference"), code(x.id)]),
    x.diagnostics.length ? card(state("warn", app.t("approve.run.gaps", { count: app.number(x.diagnostics.length) })), el("ul", {}, x.diagnostics.slice(0, 50).map((g) => el("li", {}, from(g.subject), " ", el("span", { class: "muted", dir: "auto" }, sentence(g.detail || g.reason)))))) : null,
    head(app.t("approve.run.changes")), told.changes.length ? muted(app.t("approve.run.changes.about")) : null, told.changes.length ? el("ul", { class: "care-rows" }, told.changes.map((c) => entry(app, c))) : muted(app.t("approve.run.changes.none")), told.more ? muted(app.t("approve.more", { count: app.number(told.more) })) : null,
    foot(button(app.t("approve.goback"), () => app.go(at(app, "care/runs")))));
}

export const pages = [
  { path: "/project/:project/approve", title: "approve.title", project: true, show: approved },
  { path: "/project/:project/care", title: "approve.care", project: true, show: care },
];
