// Causes and corrections. The program decides who may do what, and the page says it before the click.
import { el, button, primary, link, row, card, tag, state, quote, code, title, head, muted, text, field, input, select } from "../parts.js";

const STEPS = ["group", "words", "approve", "change", "check"];
const OPEN = ["candidate", "confirmed", "disputed", "proposal"];
const SETTLED = ["closed", "withdrawn", "accepted"];
const SIDES = ["docs", "product", "publication", "translation", "policy"];
const RANK = ["Critical", "High", "Medium", "Low"];
const MANY = 12;
const results = new Map(); // what the last look at a correction found, as long as this window is open
const chosen = { step: "", owner: "", mine: false };

// Where a cause stands and which sentence says what comes next.
function standing(cause) {
  const now = cause.fix?.status;
  if (!OPEN.includes(cause.status)) return ["done", cause.status];
  if (cause.status !== "confirmed") return ["group", cause.status === "disputed" ? "disputed" : cause.findings.length > 1 ? "proposal" : "one"];
  const step = { proposed: "approve", approved: "change", applied: "change", awaiting_verification: "check" }[now];
  return step ? [step, now] : ["words", ["rejected", "failed", "reopened"].includes(now) ? now : "none"];
}
const waits = (cause) => cause.until && Object.keys(cause.statuses).every((x) => x === "deferred" || SETTLED.includes(x));
// What this person can do without being refused for taking part in it.
function mine(cause) {
  const [step, key] = standing(cause);
  if (step === "done" || waits(cause)) return false;
  return key === "disputed" ? !cause.partial : ["approve", "check"].includes(step) ? !cause.fix.own : true;
}

const to = (app, kind, id) => `/project/${app.project}/correct/${kind}/${id}`;
const own = (value, given = {}) => el("p", { dir: "auto", ...given }, value);
const sides = (app, values = SIDES) => values.map((x) => [x, app.t(`correct.owner.${x}`)]);
const severity = (app, value) => tag(app.t(`correct.severity.${value}`), value.toLowerCase());
const day = (value) => value.slice(0, 10);
// A moment on the clock of this person, written as the reports write a date.
const moment = (value) => new Intl.DateTimeFormat("sv-SE", { dateStyle: "short", timeStyle: "short" }).format(new Date(value));
const more = (label, ...children) => el("details", {}, el("summary", {}, label), el("div", { class: "inside" }, children));
const tail = (app, value) => (value ? el("time", { class: "muted", dateTime: value }, app.t("correct.on", { date: moment(value) })) : null);

// A long list begins with its first members. The rest is one click away and is never left out silently.
function many(app, items, show, count = MANY) {
  const box = el("ul", { class: "plain" }, items.slice(0, count).map((x) => el("li", {}, show(x))));
  if (items.length <= count) return box;
  const rest = link(app.t("correct.more", { count: app.number(items.length - count) }), () => { box.append(...items.slice(count).map((x) => el("li", {}, show(x)))); rest.remove(); });
  return el("div", {}, box, rest);
}

// Decisions -------------------------------------------------------------------------------------------------------

class Missing extends Error {} // Something is not chosen or written yet. Nothing was sent.
// A refusal is shown in the words of the program, at the place of the click. What somebody typed stays.
function refused(app, problem) {
  const kind = problem.code === 130 ? "stopped" : problem.code === 4 ? "broken" : "refused";
  return el("div", { class: "refused" }, state(kind === "stopped" ? "warn" : "error", app.t(`correct.${kind}`)), quote(problem.message), muted(app.t(`correct.${kind}.next`)), link(app.t("correct.overview"), () => app.go(`/project/${app.project}`)));
}
// Fields, one button, and the answer below it. The button stays off after a success, until the page shows the new state, so a second click does nothing.
function decision(app, { fields = [], needs = [], label, act, main = true, off = false }) {
  const told = el("div", { role: "alert" });
  const send = (main ? primary : button)(label, async () => {
    const empty = needs.filter((x) => !x.value.trim());
    for (const x of needs) x.setAttribute("aria-invalid", String(empty.includes(x)));
    if (empty.length) { told.replaceChildren(state("warn", app.t("correct.fill"))); empty[0].focus(); return; }
    send.disabled = true;
    told.replaceChildren();
    try { await act(); } catch (problem) { console.warn(problem); told.replaceChildren(problem instanceof Missing ? state("warn", problem.message) : refused(app, problem)); send.disabled = false; }
  }, { disabled: off });
  return el("div", { class: "decision" }, fields, row(send), told);
}
const words = (value = "", rows = 2) => { const box = el("textarea", { rows, dir: "auto" }); box.value = value; return box; };
function why(app, hint = app.t("correct.reason.hint")) { const box = words(); return [box, field(app.t("correct.reason"), box, hint)]; }
const run = (app, name, given, told) => app.start(`correct.${name}`, { project: app.project, ...given }, { title: app.t(told) });
const after = (app, path, told) => { app.go(path); app.say(app.t(told)); };

function unnamed(app) {
  const name = input("", { autocomplete: "name", dir: "auto" });
  return el("div", {}, state("warn", app.t("correct.name.title")), muted(app.t("correct.name.why")),
    decision(app, { fields: [field(app.t("correct.name.field"), name)], needs: [name], label: app.t("correct.save"), act: () => app.settings({ person: name.value.trim() }) }));
}
const elsewhere = (app, told) => el("div", {}, state("off", app.t(told)), muted(app.t("correct.other.how", { person: app.person })));

// The difference --------------------------------------------------------------------------------------------------

const PIECES = /\s+|[\p{L}\p{M}\p{N}_]+|[^\s\p{L}\p{M}\p{N}_]/gu;
// Which words of two texts are not in the other one. Very long texts are only compared at their edges.
export function difference(before, now) {
  const a = before.match(PIECES) ?? [], b = now.match(PIECES) ?? [];
  let first = 0, last = 0;
  while (first < a.length && first < b.length && a[first] === b[first]) first++;
  while (last < a.length - first && last < b.length - first && a[a.length - 1 - last] === b[b.length - 1 - last]) last++;
  const x = a.slice(first, a.length - last), y = b.slice(first, b.length - last), wide = y.length + 1;
  const same = [new Set(), new Set()];
  if (x.length * y.length <= 250000) {
    const best = new Uint32Array((x.length + 1) * wide);
    for (let i = x.length - 1; i >= 0; i--) for (let j = y.length - 1; j >= 0; j--) best[i * wide + j] = x[i] === y[j] ? best[(i + 1) * wide + j + 1] + 1 : Math.max(best[(i + 1) * wide + j], best[i * wide + j + 1]);
    for (let i = 0, j = 0; i < x.length && j < y.length;) {
      if (x[i] === y[j]) { same[0].add(i++); same[1].add(j++); } else if (best[(i + 1) * wide + j] >= best[i * wide + j + 1]) i++; else j++;
    }
  }
  return [a, b].map((all, side) => {
    const parts = [];
    all.forEach((piece, n) => {
      const kept = n < first || n >= all.length - last || same[side].has(n - first);
      if (parts.at(-1)?.kept === kept) parts.at(-1).text += piece; else parts.push({ kept, text: piece });
    });
    // A blank between two changed words belongs to them, or every word gets a mark of its own.
    return parts.reduce((done, part, n) => {
      const joins = part.kept && !part.text.trim() && done.length && n < parts.length - 1;
      if (done.length && (joins || part.kept === done.at(-1).kept)) done.at(-1).text += part.text; else done.push({ ...part });
      return done;
    }, []);
  });
}
const LONG = 320;
function marked(app, parts, mark) {
  return parts.map((part, n) => {
    if (!part.kept) return el(mark, {}, part.text);
    if (part.text.length <= LONG) return part.text;
    const [start, end] = [n ? part.text.slice(0, 80) : "", n < parts.length - 1 ? part.text.slice(-80) : ""];
    const box = el("span", {}, start, el("button", { type: "button", class: "gapped", "aria-label": app.t("correct.whole"), title: app.t("correct.whole"), on: { click: () => box.replaceChildren(part.text) } }, "…"), end);
    return box;
  });
}
// Old and new, each with a sign, a word and its own direction.
function change(app, before, now) {
  const [old, fresh] = difference(before, now);
  const side = (sign, label, kind, body) => el("div", { class: "side", data: { kind } }, el("span", { class: "sign", "aria-hidden": "true" }, sign), el("span", { class: "label" }, app.t(label)), el("div", { class: "words", dir: "auto" }, body));
  return el("div", { class: "change" }, side("−", "correct.before", "old", now ? marked(app, old, "del") : before), now ? side("+", "correct.after", "new", marked(app, fresh, "ins")) : null);
}
// The lines of a patch. Every line keeps its own direction, and its sign stands apart from it.
function lines(app, patch) {
  const all = patch.replace(/\n$/, "").split("\n");
  const show = (line) => {
    if (line.startsWith("diff --git ")) return el("div", { class: "file", dir: "ltr" }, line.slice(11));
    if (/^(---|\+\+\+) (a\/|b\/|"|\/dev\/null)|^(new|deleted) file mode /.test(line)) return null;
    const [sign, kind] = { "+": ["+", "new"], "-": ["−", "old"], "@": ["", "place"], "\\": ["", "place"] }[line[0]] ?? ["", ""];
    return el("div", { class: "line", data: { kind } }, el("span", { class: "sign" }, sign), el("span", { dir: "auto" }, kind === "place" ? line : line.slice(1)));
  };
  const box = el("div", { class: "patch", tabIndex: 0, role: "group", "aria-label": app.t("correct.files") }, all.slice(0, 200).map(show));
  if (all.length > 200) box.append(muted(app.t("correct.cut", { count: app.number(all.length - 200) })));
  return box;
}

// Overview --------------------------------------------------------------------------------------------------------

const never = (app) => el("div", { class: "never" }, el("span", { class: "sign", "aria-hidden": "true" }, "i"), el("p", {}, el("strong", {}, app.t("correct.never")), " ", app.t("correct.never.how")));
// The way of a correction. A finished step has a tick, and the present one a name for screen readers.
function way(app, now) {
  const at = now === "done" ? STEPS.length : STEPS.indexOf(now);
  return el("ol", { class: "way", "aria-label": app.t("correct.way") }, STEPS.map((x, n) => el("li", { data: { state: n < at ? "past" : n === at ? "now" : "later" }, "aria-current": n === at ? "step" : null },
    el("span", { class: "dot", "aria-hidden": "true" }, n < at ? "✓" : String(n + 1)), el("span", {}, app.t(`correct.step.${x}`)))));
}

async function overview(root, app) {
  const { causes, proposals } = await app.ask("correct.list", { project: app.project });
  const all = [...proposals, ...causes].filter((x) => !["merged", "split"].includes(x.status));
  const part = (x) => (waits(x) && standing(x)[0] !== "done" ? "later" : standing(x)[0]);
  all.sort((a, b) => RANK.indexOf(a.severity) - RANK.indexOf(b.severity) || b.findings.length - a.findings.length);
  root.append(title(app.t("correct.title")), muted(app.t("correct.about")), never(app));
  if (!all.length) {
    root.append(card(head(app.t("correct.empty")), text(app.t("correct.empty.why")), row(primary(app.t("correct.overview"), () => app.go(`/project/${app.project}`)))));
    return;
  }
  const list = el("div", {}), top = el("div", { class: "steps", role: "group", "aria-label": app.t("correct.way") });
  const owners = [...new Set(all.map((x) => x.owner))];
  if (chosen.owner && !owners.includes(chosen.owner)) chosen.owner = "";
  const fill = () => {
    const seen = all.filter((x) => (!chosen.owner || x.owner === chosen.owner) && (!chosen.mine || mine(x)));
    const parts = {};
    for (const x of seen) (parts[part(x)] ??= []).push(x);
    const pick = (x) => { chosen.step = chosen.step === x ? "" : x; fill(); top.querySelector(`[data-step="${x}"]`)?.focus(); };
    top.replaceChildren(...[...STEPS, "later", "done"].filter((x) => STEPS.includes(x) || parts[x]).map((x, n) => el("button", { type: "button", data: { step: x }, "aria-pressed": String(chosen.step === x), on: { click: () => pick(x) } },
      el("span", { class: "dot", "aria-hidden": "true" }, STEPS.includes(x) ? String(n + 1) : x === "done" ? "✓" : "○"), el("span", {}, app.t(`correct.step.${x}`)), el("strong", {}, app.number(parts[x]?.length ?? 0)))));
    const shown = chosen.step ? [chosen.step] : [...STEPS, "later"];
    const found = shown.filter((x) => parts[x]);
    list.replaceChildren(...(found.length ? found.map((x) => el("section", {}, head(app.t(`correct.step.${x}`)), muted(app.t(`correct.step.${x}.about`)), many(app, parts[x], (c) => short(app, c), 30))) : [card(text(app.t(chosen.step || chosen.owner || chosen.mine ? "correct.nothing" : "correct.nothing.open")), chosen.step || chosen.owner || chosen.mine ? row(button(app.t("correct.all"), () => { Object.assign(chosen, { step: "", owner: "", mine: false }); app.go(`/project/${app.project}/correct`); })) : null)]));
  };
  const who = select([["", app.t("correct.owner.all")], ...sides(app, owners)], chosen.owner, { on: { change: (e) => { chosen.owner = e.target.value; fill(); } } });
  const only = el("input", { type: "checkbox", checked: chosen.mine, on: { change: (e) => { chosen.mine = e.target.checked; fill(); } } });
  root.append(top, el("div", { class: "filters" }, field(app.t("correct.owner"), who), el("label", { class: "tick" }, only, app.t("correct.mine"))), list);
  fill();
}

function short(app, cause) {
  const [step, key] = standing(cause), open = () => app.go(to(app, "cause", cause.id));
  const fix = cause.fix && !["group", "words"].includes(step);
  return el("div", { class: "card item" }, row(severity(app, cause.severity), el("span", { class: "muted" }, app.t("correct.counts", { findings: app.number(cause.findings.length), places: app.number(cause.places.length) })), el("span", { class: "muted" }, app.t("correct.acts", { owner: app.t(`correct.owner.${cause.owner}`) }))),
    el("h3", { dir: "auto" }, cause.title), waits(cause) ? state("off", app.t("correct.until", { day: day(cause.until) })) : null,
    text(app.t(`correct.next.${key}`)), ["approve", "check"].includes(step) && cause.fix.own ? state("off", app.t("correct.other")) : null,
    row(button(app.t(fix ? "correct.open.fix" : "correct.open.cause"), fix ? () => app.go(to(app, "fix", cause.fix.id)) : open), fix ? link(app.t("correct.open.cause"), open) : null));
}

// One cause -------------------------------------------------------------------------------------------------------

const back = (app) => el("div", { class: "crumb" }, link(app.t("correct.back"), () => app.go(`/project/${app.project}/correct`)));
const past = (app, rows, kind) => more(app.t("correct.history"), el("ol", { class: "past" }, [...rows].reverse().map((x) => el("li", {}, el("strong", {}, app.t(`correct.${kind}.${x.status}`)), " · ", el("bdi", {}, x.actor), " · ", tail(app, x.at), x.reason ? own(x.reason, { class: "muted" }) : null))));

async function oneCause(root, app, id) {
  const [{ cause }, { causes, proposals }] = await Promise.all([app.ask("correct.cause", { project: app.project, cause: id }), app.ask("correct.list", { project: app.project })]);
  const [step, key] = standing(cause), here = to(app, "cause", cause.id);
  const next = card(head(app.t("correct.next")), text(app.t(`correct.next.${key}`)));
  root.append(back(app), el("h1", { dir: "auto" }, cause.title), row(severity(app, cause.severity), tag(app.t(`correct.cause.${cause.status}`), "info"), el("span", { class: "muted" }, app.t("correct.acts", { owner: app.t(`correct.owner.${cause.owner}`) })), waits(cause) ? state("off", app.t("correct.until", { day: day(cause.until) })) : null),
    step === "done" && key !== "resolved" ? "" : way(app, step), next);
  if (step !== "done" && !app.person) next.append(unnamed(app));
  else if (["proposal", "one"].includes(key)) next.append(agree(app, cause, here));
  else if (key === "disputed") next.append(settle(app, cause, here));
  else if (step === "words") next.append(prepare(app, cause));
  else if (cause.fix) next.append(row(primary(app.t("correct.open.fix"), () => app.go(to(app, "fix", cause.fix.id)))));
  if (step === "done" && cause.reason) next.append(own(cause.reason, { class: "muted" }));
  root.append(card(head(app.t("correct.why")), own(cause.mechanism), head(app.t("correct.remedy")), own(cause.remedy)));
  if (cause.same.length && OPEN.includes(cause.status)) root.append(card(state("warn", app.t("correct.same")), app.person ? joining(app, cause.id, cause.same, here, "correct.same.join") : null));
  root.append(el("section", {}, head(app.t("correct.problems", { count: app.number(cause.members.length) })), many(app, cause.members, (x) => problem(app, x), 20)));
  if (cause.status !== "proposal") {
    if (step !== "done" && app.person) root.append(el("section", {}, head(app.t("correct.alter")), ...alterations(app, cause, causes, proposals, here)));
    root.append(past(app, cause.history, "cause"));
  }
}

const seeing = (app, finding) => link(app.t("correct.problem.open"), () => app.go(`/project/${app.project}/review/finding/${finding}`));
const problem = (app, found) => el("div", { class: "card item" }, row(severity(app, found.severity), el("span", { class: "muted" }, app.t(`correct.finding.${found.status}`)), found.until ? el("span", { class: "muted" }, app.t("correct.until", { day: day(found.until) })) : null),
  many(app, found.places, (p) => [code(p.place), p.text ? quote(p.text) : null], 5), found.places.every((p) => !p.text) && found.actual ? own(found.actual) : null, seeing(app, found.id));

const joining = (app, cause, findings, path, label) => { const [box, asked] = why(app); return decision(app, { fields: [asked], needs: [box], label: app.t(label), act: async () => { await run(app, "join", { cause, findings, reason: box.value }, "correct.doing.save"); after(app, path, "correct.done.join"); } }); };

// Findings to choose from, each with its place and its sentence.
function choice(app, members, on, checked) {
  const boxes = members.map((x) => el("input", { type: "checkbox", checked, value: x.id, on: { change: on } }));
  return [boxes, el("div", { class: "choice" }, members.map((x, n) => el("label", { class: "tick" }, boxes[n], el("span", {}, code(x.places[0]?.place ?? ""), " ", el("bdi", {}, x.places[0]?.text || x.title)))))];
}
function some(app, boxes) {
  const taken = boxes.filter((x) => x.checked).map((x) => x.value);
  if (!taken.length) throw new Missing(app.t("correct.choose"));
  return taken;
}
function described(app, cause, fresh = false) {
  const name = input(fresh ? "" : cause.title, { dir: "auto" }), how = words(fresh ? "" : cause.mechanism), cure = words(fresh ? "" : cause.remedy);
  const fields = [field(app.t("correct.words.title"), name), field(app.t("correct.words.how"), how), field(app.t("correct.words.cure"), cure)];
  return { needs: [name, how, cure], fields, given: () => ({ title: name.value, mechanism: how.value, remedy: cure.value }) };
}

function agree(app, cause, here) {
  if (cause.joins) return el("div", {}, text(app.t("correct.joins")), row(link(app.t("correct.joins.see"), () => app.go(to(app, "cause", cause.joins)))), joining(app, cause.joins, [cause.id], to(app, "cause", cause.joins), "correct.joins.do"));
  const [box, asked] = why(app), told = described(app, cause), other = el("div", { hidden: true }, muted(app.t("correct.part.words")), told.fields);
  const [boxes, list] = choice(app, cause.members, () => { other.hidden = boxes.every((x) => x.checked); }, true);
  return decision(app, { fields: [cause.status === "proposal" && cause.members.length > 1 ? el("fieldset", {}, el("legend", {}, app.t("correct.part")), list) : null, other, asked], needs: [box], label: app.t(cause.members.length > 1 ? "correct.agree" : "correct.agree.one"),
    act: async () => {
      const taken = some(app, boxes), whole = taken.length === boxes.length;
      const done = await run(app, "confirm", { ids: whole ? [cause.id] : taken, ...(whole ? {} : told.given()), reason: box.value }, "correct.doing.save");
      after(app, to(app, "cause", done.outcome.result.causes[0].id), "correct.done.agree");
    } });
}

function settle(app, cause, here) {
  const said = el("ul", { class: "plain" }, el("li", {}, app.t("correct.dispute.now", { owner: app.t(`correct.owner.${cause.owner}`) })), cause.positions.map((x) => el("li", {}, el("bdi", {}, el("strong", {}, x.actor)), " · ", app.t(`correct.owner.${x.owner}`), own(x.reason, { class: "muted" }))));
  return el("div", {}, said, cause.partial ? elsewhere(app, "correct.dispute.partial") : owner(app, cause, here, false));
}
function owner(app, cause, here, dispute) {
  const [box, asked] = why(app), who = select(sides(app, dispute ? SIDES.filter((x) => x !== cause.owner) : SIDES), dispute || cause.owner === "unassigned" ? SIDES.find((x) => x !== cause.owner) : cause.owner);
  return decision(app, { fields: [field(app.t("correct.owner"), who), asked], needs: [box], label: app.t(dispute ? "correct.dispute.do" : "correct.save"), main: cause.status === "disputed",
    act: async () => { await run(app, "owner", { cause: cause.id, owner: who.value, dispute, reason: box.value }, "correct.doing.save"); after(app, here, dispute ? "correct.done.dispute" : "correct.done.assign"); } });
}

function prepare(app, cause, first = true) {
  const go = async (name, given, told) => {
    const done = await run(app, name, given, told), fix = done.outcome.result.fix;
    if (name === "applied") results.set(fix.id, fix);
    after(app, to(app, "fix", fix.id), name === "applied" ? "correct.done.applied" : "correct.done.propose");
  };
  return el("div", {}, muted(app.t("correct.prepare.duty", { person: app.person })),
    decision(app, { label: app.t(cause.fix ? "correct.prepare.again" : "correct.prepare"), main: first, act: () => go("propose", { cause: cause.id }, "correct.doing.propose") }),
    first && more(app.t("correct.already"), muted(app.t("correct.already.how", { person: app.person })), decision(app, { label: app.t("correct.already.do"), main: false, act: () => go("applied", { id: cause.id }, "correct.doing.look") })));
}

function alterations(app, cause, causes, proposals, here) {
  const save = (name, given, told) => async () => { await run(app, name, { cause: cause.id, ...given() }, "correct.doing.save"); after(app, here, told); };
  const parts = [], busy = () => state("warn", app.t("correct.busy"));
  if (cause.status !== "disputed") parts.push(more(app.t("correct.assign"), muted(app.t("correct.assign.about")), owner(app, cause, here, false), head(app.t("correct.dispute")), muted(app.t("correct.dispute.about")), owner(app, cause, here, true)));
  // A date: the findings open again on that day.
  const [late, askedLate] = why(app), until = el("input", { type: "date", min: new Date(Date.now() + 864e5).toISOString().slice(0, 10) });
  if (cause.own) parts.push(more(app.t("correct.wait"), elsewhere(app, "correct.wait.own")));
  else parts.push(more(app.t("correct.wait"), muted(app.t("correct.wait.about")), decision(app, { fields: [field(app.t("correct.wait.day"), until), askedLate], needs: [until, late], main: false, label: app.t("correct.wait.do"), act: save("wait", () => ({ until: until.value, reason: late.value }), "correct.done.wait") }),
    cause.until ? (() => { const [box, asked] = why(app); return decision(app, { fields: [asked], needs: [box], main: false, label: app.t("correct.wait.end"), act: save("wait", () => ({ reason: box.value }), "correct.done.on") }); })() : null));
  if (cause.status === "confirmed") {
    const told = described(app, cause), [box, asked] = why(app);
    parts.push(more(app.t("correct.reword"), decision(app, { fields: [told.fields, asked], needs: [...told.needs, box], main: false, label: app.t("correct.save"), act: async () => { await run(app, "confirm", { ids: [cause.id], ...told.given(), reason: box.value }, "correct.doing.save"); after(app, here, "correct.done.save"); } })));
  }
  const free = proposals.filter((x) => !cause.same.includes(x.id));
  if (free.length) {
    const pick = select(free.map((x) => [x.id, `${x.title.slice(0, 90)} (${app.number(x.findings.length)})`]), free[0].id), [box, asked] = why(app);
    parts.push(more(app.t("correct.add"), muted(app.t("correct.add.about")), decision(app, { fields: [field(app.t("correct.add.which"), pick), asked], needs: [box], main: false, label: app.t("correct.same.join"), act: save("join", () => ({ findings: [pick.value], reason: box.value }), "correct.done.join") })));
  }
  if (cause.status === "disputed") return parts;
  const others = causes.filter((x) => x.id !== cause.id && x.status === "confirmed");
  if (others.length) {
    const pick = select(others.map((x) => [x.id, x.title.slice(0, 90)]), others[0].id), [box, asked] = why(app), told = described(app, cause);
    parts.push(more(app.t("correct.merge"), cause.busy ? busy() : [muted(app.t("correct.merge.about")), decision(app, { fields: [field(app.t("correct.merge.which"), pick), told.fields, asked], needs: [...told.needs, box], main: false, label: app.t("correct.merge.do"),
      act: async () => { const done = await run(app, "merge", { causes: [cause.id, pick.value], ...told.given(), reason: box.value }, "correct.doing.save"); after(app, to(app, "cause", done.outcome.result.causes[0].id), "correct.done.merge"); } })]));
  }
  if (cause.members.length > 1) {
    const [boxes, list] = choice(app, cause.members, null, false), told = described(app, cause, true), [box, asked] = why(app);
    parts.push(more(app.t("correct.split"), cause.busy ? busy() : [muted(app.t("correct.split.about")), decision(app, { fields: [el("fieldset", {}, el("legend", {}, app.t("correct.split.which")), list), told.fields, asked], needs: [...told.needs, box], main: false, label: app.t("correct.split.do"),
      act: async () => { const done = await run(app, "split", { cause: cause.id, findings: some(app, boxes), ...told.given(), reason: box.value }, "correct.doing.save"); after(app, to(app, "cause", done.outcome.result.causes[0].id), "correct.done.split"); } })]));
  }
  const [box, asked] = why(app);
  parts.push(more(app.t("correct.apart"), cause.busy ? busy() : [muted(app.t("correct.apart.about")), decision(app, { fields: [asked], needs: [box], main: false, label: app.t("correct.apart"), act: async () => { await run(app, "withdraw", { cause: cause.id, reason: box.value }, "correct.doing.save"); after(app, `/project/${app.project}/correct`, "correct.done.apart"); } })]));
  return parts;
}

// One correction --------------------------------------------------------------------------------------------------

async function oneFix(root, app, id) {
  const { fix } = await app.ask("correct.fix", { project: app.project, fix: id });
  const { cause } = await app.ask("correct.cause", { project: app.project, cause: fix.cause });
  const [step] = standing({ ...cause, fix }), here = to(app, "fix", fix.id), seen = results.get(fix.id);
  const found = seen?.revision === fix.revision ? seen : null;
  const next = card(head(app.t("correct.next")), text(app.t(`correct.next.${fix.status === "verified" ? "verified" : fix.status}`)));
  root.append(back(app), el("h1", { dir: "auto" }, fix.title), row(severity(app, cause.severity), tag(app.t(`correct.fix.${fix.status}`), { verified: "good", failed: "high", reopened: "high" }[fix.status] ?? "info"), el("span", { class: "muted" }, app.t("correct.by"), " ", el("bdi", {}, fix.editor)),
    fix.approved_by ? el("span", { class: "muted" }, app.t("correct.approved"), " ", el("bdi", {}, fix.approved_by)) : null, fix.verifier ? el("span", { class: "muted" }, app.t("correct.verified"), " ", el("bdi", {}, fix.verifier)) : null, link(app.t("correct.open.cause"), () => app.go(to(app, "cause", cause.id)))),
    way(app, step), next);
  if (["rejected", "failed", "reopened"].includes(fix.status) && fix.reason) next.append(quote(fix.reason));
  if (step !== "done" && !app.person) next.append(unnamed(app));
  else if (fix.status === "proposed") next.append(approval(app, fix, here, () => prepare(app, { ...cause, fix }, false)));
  else if (["approved", "applied"].includes(fix.status)) next.append(applying(app, fix, here));
  else if (fix.status === "awaiting_verification") next.append(checking(app, fix, found, here));
  else if (step === "words") next.append(prepare(app, { ...cause, fix }));
  if (found) root.append(report(app, fix, cause, found, here));
  const texts = new Map(); // the words that this person writes for single places
  const trial = ["proposed", "approved", "rejected"].includes(fix.status), free = step !== "done" && app.person && ["proposed", "failed", "reopened", "rejected"].includes(fix.status);
  root.append(el("section", {}, head(app.t("correct.change")), own(fix.summary), many(app, alike(fix.places), (x) => place(app, x, free ? texts : null, trial))));
  if (free && fix.places.some((x) => x.passage)) root.append(card(muted(app.t("correct.own.duty", { person: app.person })), decision(app, { label: app.t("correct.own.do"), main: false, act: async () => {
    const written = [...texts].map(([ident, box]) => ({ place: ident, box })).filter((x) => x.box.value.trim() && x.box.value !== x.box.dataset.passage).map((x) => ({ place: x.place, text: x.box.value }));
    if (!written.length) throw new Missing(app.t("correct.own.none"));
    await run(app, "propose", { cause: cause.id, words: written }, "correct.doing.propose");
    after(app, here, "correct.done.propose");
  } })));
  const worse = trial ? fix.opened.filter((x) => x.kind !== "unpublished") : [], late = trial ? fix.opened.filter((x) => x.kind === "unpublished") : [];
  if (worse.length) root.append(card(state("warn", app.t("correct.worse")), muted(app.t("correct.worse.about")), many(app, worse, (x) => [x.places.map((p) => code(p)), own(x.title), x.reason !== x.title ? own(x.reason, { class: "muted" }) : null])));
  if (late.length) root.append(card(state("off", app.t("correct.late")), many(app, late.flatMap((x) => x.places), (x) => code(x))));
  if (fix.claims.length) root.append(card(state("warn", app.t("correct.claims")), muted(app.t("correct.claims.about")), many(app, fix.claims, (x) => [code(x.file), x.after ? change(app, x.before, x.after) : own(x.before), x.note ? own(x.note, { class: "muted" }) : null])));
  if (Object.keys(fix.patches).length) root.append(more(app.t("correct.files"), muted(app.t("correct.files.about")), row(download(app, fix)), Object.values(fix.patches).map((x) => lines(app, x))));
  for (const x of [...fix.verifications].reverse()) root.append(proof(app, x));
  root.append(past(app, fix.history, "fix"));
}

// Places that need the same are shown once, with a list of where they stand.
function alike(places) {
  const groups = new Map();
  for (const x of places) {
    const key = JSON.stringify([x.before, x.after, x.state, x.way, x.note, x.passage, x.words]);
    if (groups.has(key)) groups.get(key).push(x); else groups.set(key, [x]);
  }
  return [...groups.values()];
}
const TONES = { settled: "ok", changed: "ok", right: "ok", gone: "ok", wrong: "error", open: "off", publish: "off" };
function place(app, group, texts, trial) {
  const one = group[0], told = el("span", { role: "status", class: "muted" });
  const box = el("div", { class: "card item" }, row(state(TONES[one.state] ?? "warn", app.t(`correct.place.${one.state}`))), many(app, group, (x) => code(x.place), 8), one.before || one.after ? change(app, one.before, one.after) : null, one.note ? own(one.note, { class: "muted" }) : null);
  if (trial && !one.after) box.append(text(app.t(`correct.place.${one.state}.next`)));
  if (one.after) box.append(row(button(app.t("correct.copy"), async () => {
    try { await navigator.clipboard.writeText(one.after); told.textContent = app.t("correct.copied"); }
    catch { getSelection().selectAllChildren(box.querySelector('.side[data-kind="new"] .words')); told.textContent = app.t("correct.marked"); }
  }), told));
  if (texts && one.passage) {
    const area = words(one.words || one.passage, 3);
    area.dataset.passage = one.passage.replace(/\r\n/g, "\n");
    for (const x of group) texts.set(x.occurrence.split("@")[0], area);
    const part = more(app.t("correct.own"), field(app.t("correct.own.field"), area, app.t("correct.own.hint")));
    part.open = ["unwritten", "wrong"].includes(one.state);
    box.append(part);
  }
  return box;
}

function download(app, fix) {
  return button(app.t("correct.download"), app.attempt(async () => {
    const { files } = await app.ask("correct.files", { project: app.project, fix: fix.id, revision: fix.revision });
    for (const file of files) {
      const url = URL.createObjectURL(await app.file(file.token)), a = el("a", { href: url, download: file.name });
      document.body.append(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 10000);
    }
    app.say(app.t("correct.downloaded", { files: files.map((x) => x.name).join(", ") }));
  }));
}

// `again` prepares the correction a second time, for example after a document changed.
function approval(app, fix, here, again) {
  const [box, asked] = why(app), [bad, askedBad] = why(app), bare = fix.places.filter((x) => !x.after && x.way === "text").length;
  const say = (name, reason, told) => async () => { await run(app, name, { fix: fix.id, revision: fix.revision, reason: reason.value }, "correct.doing.save"); after(app, here, told); };
  return el("div", {}, fix.own ? elsewhere(app, "correct.approve.own") : muted(app.t("correct.approve.about")), bare ? state("warn", app.t("correct.approve.bare", { count: app.number(bare) })) : null,
    fix.own ? null : decision(app, { fields: [asked], needs: [box], label: app.t("correct.approve.do"), act: say("approve", box, "correct.done.approve") }),
    more(app.t("correct.reject"), muted(app.t("correct.reject.about")), decision(app, { fields: [askedBad], needs: [bad], main: false, label: app.t("correct.reject"), act: say("reject", bad, "correct.done.reject") })), more(app.t("correct.prepare.again"), again()));
}

function applying(app, fix, here) {
  const steps = ["one", "two", "three"].map((x) => el("li", {}, app.t(`correct.apply.${x}`))), [bad, asked] = why(app);
  return el("div", {}, never(app), el("ol", {}, steps), Object.keys(fix.patches).length ? row(download(app, fix), el("span", { class: "muted" }, app.t("correct.download.about"))) : null, muted(app.t("correct.apply.duty", { person: app.person })),
    decision(app, { label: app.t("correct.apply.do"), act: async () => {
      const done = await run(app, "applied", { id: fix.id }, "correct.doing.look");
      results.set(fix.id, done.outcome.result.fix);
      after(app, here, "correct.done.applied");
    } }),
    more(app.t("correct.reject"), muted(app.t("correct.reject.about")), decision(app, { fields: [asked], needs: [bad], main: false, label: app.t("correct.reject"), act: async () => { await run(app, "reject", { fix: fix.id, revision: fix.revision, reason: bad.value }, "correct.doing.save"); after(app, here, "correct.done.reject"); } })));
}

function checking(app, fix, found, here) {
  if (fix.own) return elsewhere(app, "correct.check.own");
  const [box, asked] = why(app, app.t("correct.check.hint")), read = (found?.places ?? []).filter((x) => ["inspect", "unread"].includes(x.state));
  const boxes = read.map((x) => el("input", { type: "checkbox", value: x.occurrence }));
  return el("div", {}, el("ul", {}, ["former", "all", "new"].map((x) => el("li", {}, app.t(`correct.check.${x}`)))),
    decision(app, { fields: [read.length ? el("fieldset", {}, el("legend", {}, app.t("correct.inspect")), muted(app.t("correct.inspect.about")), read.map((x, n) => el("label", { class: "tick" }, boxes[n], el("span", {}, code(x.place), " ", el("bdi", {}, x.after || x.before))))) : null, asked], needs: [box], label: app.t("correct.check.do"),
      act: async () => {
        const done = await run(app, "verify", { fix: fix.id, reason: box.value, inspected: boxes.filter((x) => x.checked).map((x) => x.value) }, "correct.doing.check"), told = done.outcome.result;
        results.set(fix.id, told.fix);
        after(app, here, told.verified ? "correct.done.verified" : told.fix.status === "failed" ? "correct.done.failed" : "correct.done.open");
      } }));
}

// What the last look at the documents found, place by place, and what else is in the way.
function report(app, fix, cause, found, here) {
  const groups = Object.entries(found.states).map(([key]) => [key, found.places.filter((x) => x.state === key)]);
  const parts = groups.map(([key, places]) => el("div", { class: "group" }, state(TONES[key] ?? "warn", app.t(`correct.found.${key}`)), many(app, places, (x) => [code(x.place), x.note && !["right", "gone"].includes(key) ? own(x.note, { class: "muted" }) : null, ["review", "own", "same", "untested"].includes(key) ? seeing(app, x.finding) : null], 8), ["right", "gone"].includes(key) ? null : muted(app.t(`correct.found.${key}.next`))));
  const others = (key, rows, show) => rows.length ? el("div", { class: "group" }, state("warn", app.t(`correct.around.${key}`)), many(app, rows, show, 8)) : null;
  const told = (x) => [x.places.map((p) => code(p)), own(x.title ?? x.reason), x.finding ? seeing(app, x.finding) : null];
  return card(head(app.t("correct.found")), parts, others("others", found.others, told), found.others.length && app.person ? joining(app, cause.id, found.others.map((x) => x.finding), here, "correct.same.join") : null,
    others("unpublished", found.unpublished, told), others("brought", found.brought, told), others("disagreeing", found.disagreeing, told), others("eased", found.eased ?? [], (x) => own(x)));
}

// A verification: what was looked at, what was not, and what proves it.
function proof(app, x) {
  const good = x.outcome === "verified", rows = x.places, notes = x.receipts.flatMap((y) => y.limitations), read = rows.filter((y) => y.verdict === "inspected").length;
  const former = (y) => state(y.control === "contradicted" ? "ok" : "warn", app.t(y.witness ? "correct.proof.witness" : y.control === "contradicted" ? "correct.proof.finds" : "correct.proof.blind"));
  const show = (y) => el("div", { class: "group" }, code(y.place), el("dl", { class: "pair" }, el("dt", {}, app.t("correct.proof.now")), el("dd", {}, state(TONES[y.state] ?? "warn", app.t(`correct.found.${y.state}`)), y.after ? own(y.after) : null, y.note ? own(y.note, { class: "muted" }) : null),
    el("dt", {}, app.t("correct.proof.former")), el("dd", {}, former(y), y.before ? own(y.before) : null)));
  return card(head(app.t("correct.proof")), row(state(good ? "ok" : "error", app.t(`correct.fix.${x.outcome}`)), el("span", { class: "muted" }, el("bdi", {}, x.verifier ?? ""), " · ", tail(app, x.at))), own(x.reason),
    x.withheld ? state("warn", app.t("correct.proof.withheld")) : [
      el("h3", {}, app.t("correct.proof.was")), many(app, rows, show, 8),
      el("h3", {}, app.t("correct.proof.not")), el("ul", {}, el("li", {}, app.t("correct.proof.only")), read ? el("li", {}, app.t("correct.proof.read", { count: app.number(read) })) : null, notes.map((y) => el("li", { dir: "auto" }, y))),
      more(app.t("correct.proof.evidence"), el("dl", {}, x.receipts.map((y, n) => [el("dt", {}, app.t(n ? "correct.proof.then" : "correct.proof.today")), el("dd", {}, app.t(`correct.outcome.${y.outcome}`), " · ", code(y.revision ?? ""), " ", code(y.id))]), el("dt", {}, app.t("correct.proof.by")), el("dd", {}, code(x.receipts[0]?.environment ?? ""))))]);
}

async function show(page, app, rest) {
  const root = el("div", { class: "correct" });
  page.append(root);
  const [kind, ...parts] = rest.split("/");
  let id = parts.join("/");
  try { id = decodeURIComponent(id); } catch { /* It is no code but a part of the name. */ }
  if (id) await ({ cause: oneCause, fix: oneFix }[kind] ?? overview)(root, app, id);
  else await overview(root, app);
}

export const pages = [{ path: "/project/:project/correct", title: "correct.title", project: true, show }];
