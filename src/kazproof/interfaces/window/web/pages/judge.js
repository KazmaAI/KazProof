// The AI as the judge: who judges, how far it is, and what it found. KazProof starts no agent and sends nothing before a person agreed.
import { back, button, busy, card, check, copy, details, el, empty, facts, field, head, muted, paged, primary, program, quote, row, select, state, text, title, to } from "../parts.js";
import { taught } from "../taught.js";
import { at, deciding, flip, headed, place, sides, told } from "../judged.js";

const SOON = 2500, LATE = 20000, SILENT = 10 * 60; // milliseconds until the page counts again, and seconds without an answer after which an agent counts as stopped
const REQUESTS = [50, 200, 500]; // to choose from
const FEW = 5, SIZE = 20, NAMED = 5; // causes on the first page and in one part of the list, and names in one sentence
const MORE = ["disagree", "partial", "nothing", "overruled"], CALM = ["true", "unrelated", "noclaim"], KINDS = ["wrong", ...MORE, ...CALM];
const review = (app) => `/project/${app.project}/review`, over = (app) => `/project/${app.project}`;
const listed = (app, which) => `${place(app)}/answers/${which}`;
const silent = (now) => !now.last || (Date.parse(now.at) - Date.parse(now.last)) / 1000 > SILENT;

// When a model that this window asked came to its end or was stopped. Its last answer is new then, and still nobody works.
const ended = new Map();
const status = async (app) => ({ ...await app.ask("judge.status", { project: app.project }), ended: ended.get(app.project) });

// What stands now, in one word. The page and its tests know no other states.
export function standing(now) {
  if (!now.on) return "off";
  if (!now.checked) return "never";
  if (!now.left) return now.judged ? "done" : "nothing";
  if (!now.judged) return "ready";
  if (now.since && now.last && Date.parse(now.last) < Date.parse(now.since)) return "more"; // Nobody has answered since the last check.
  return silent(now) || now.ended && Date.parse(now.last) <= Date.parse(now.ended) ? "halted" : "working";
}

// The head of the page. It is drawn again while an agent works, and nothing below it moves.
function head_(app, now, act) {
  const t = app.t, key = standing(now), tone = { never: "off", off: "off", working: "busy", halted: "warn", more: "warn", done: "ok", nothing: "ok" }[key];
  const whole = now.judged + now.left, bar = el("progress", { max: whole, value: now.judged, "aria-label": t("judge.progress", { done: app.number(now.judged), whole: app.number(whole) }) });
  const now_ = now.agents.filter((x) => x.last && (Date.parse(now.at) - Date.parse(x.last)) / 1000 <= SILENT);
  return [el("h2", { class: "judge-now" }, key === "ready" ? t("judge.now.ready") : state(tone, t(`judge.now.${key}`))),
    ["ready"].includes(key) ? el("p", { class: "judge-count" }, t("judge.found", { count: app.number(now.left) })) : null,
    ["working", "halted", "more", "done"].includes(key) ? [bar, el("p", { class: "judge-count" }, t("judge.progress", { done: app.number(now.judged), whole: app.number(whole) }), now.last ? el("span", { class: "muted" }, " · ", app.t("judge.last", { time: "" }), app.time(now.last, "ago")) : null)] : null,
    text(t(`judge.now.${key}.about`)),
    now.agents.length ? el("p", { class: "muted" }, t("judge.agents"), ": ", now.agents.map((x, n) => [n ? " · " : "", el("bdi", {}, x.name || t("judge.unnamed")), " ", app.number(x.answers)])) : null,
    now_.length > 1 && now.left ? muted(t("judge.agents.two")) : null,
    key === "never" ? row(primary(t("judge.overview"), () => app.go(over(app)))) : key === "off" ? row(primary(t("judge.on"), act.on), button(t("judge.self"), () => app.go(review(app)))) : null];
}
function notes(app, now) {
  const t = app.t;
  if (!now.on) return [];
  return [now.outdated ? card(state("warn", t("judge.outdated")), row(button(t("judge.check"), () => app.check()))) : null,
    now.changed ? card(state("warn", t("judge.changed", { count: app.number(now.changed) })), text(t("judge.changed.about"))) : null,
    now.refused.count ? card(state("warn", t("judge.refused", { count: app.number(now.refused.count) })), text(t("judge.refused.about")), now.refused.reasons.length ? details(t("judge.refused.why"), el("ul", {}, now.refused.reasons.map((x) => el("li", {}, program(x))))) : null) : null];
}

// Two ways side by side, and what a person can do who wants neither -------------------------------------------------
const named = (app) => app.projects.find((x) => x.id === app.project)?.name ?? "";
function own(app, prepared) {
  const t = app.t, place_ = el("textarea", { class: "judge-text", rows: 14, readonly: true, spellcheck: "false", lang: app.language, dir: app.language === "ar" ? "rtl" : "ltr" });
  const inside = prepared.text ? (() => { const take = copy(prepared.text, t("judge.own.copy")); place_.value = prepared.text; return [muted(t("judge.own.or")), row(take), details(t("judge.own.show"), field(t("judge.own.text"), place_))]; })()
    : [state("error", t("judge.own.refused")), program(prepared.problem)];
  return card(el("h3", {}, t("judge.own")), text(t("judge.own.about")), taught(app, t("agents.skill.judge", { name: named(app) }), t("judge.own.step.wait")), inside, muted(t("judge.own.trust")));
}
const usable = (now) => now.models.filter((x) => !x.ended && !x.program);
function model(app, now, act) {
  const t = app.t, found = usable(now), ready = found.find((x) => x.agreed), page = `${place(app)}/model`;
  return card(el("h3", {}, t("judge.model")), text(t("judge.model.about")), ready ? muted(t("judge.model.agreed", { name: ready.name, date: ready.agreed.slice(0, 10) })) : null,
    row(ready ? [button(t("judge.model.go"), act.model(ready)), to(t("judge.model.again"), page)] : button(t("judge.model.look"), () => app.go(page))));
}

// An AI program of this computer. One is chosen in advance, and one tick and one button are enough.
function installed(app, now, act) {
  const t = app.t, box_ = el("section", { class: "card judge-installed" }), allowed = now.models.find((x) => x.program && x.agreed && !x.ended && x.calls);
  const draw = (...children) => box_.replaceChildren(el("h3", {}, t("judge.installed")), ...children.flat(Infinity).filter(Boolean));
  async function ask() {
    draw(text(t("judge.installed.about")), busy(t("judge.installed.looking")));
    let told;
    try { told = await app.ask("judge.programs", { project: app.project }); } catch (problem) { if (problem.kind) throw problem; draw(state("error", t("judge.installed.unread")), program(problem.message), row(button(t("app.again"), app.attempt(ask)))); return; }
    if (!box_.isConnected) return;
    const ready = told.programs.filter((x) => x.state === "ready"), rest = told.programs.filter((x) => x.state === "untried");
    const names = (some) => some.map((x) => x.title).join(app.language === "ar" ? "، " : ", "), others = rest.length ? muted(t("judge.installed.untried", { names: names(rest) })) : null;
    if (!ready.length) { draw(text(t("judge.installed.none", { names: names(told.programs.filter((x) => x.state === "missing" && !x.why)) })), others, row(button(t("judge.installed.look"), app.attempt(ask)))); return; }
    let one = ready.find((x) => x.name === told.chosen) ?? ready[0];
    const inside = el("div");
    const form = () => {
      const former = told.former?.program === one.name ? told.former : null, models = former && !one.models.includes(former.model) ? [former.model, ...one.models] : one.models;
      const chosen = { model: former?.model ?? models[0], effort: former?.effort || one.effort, requests: told.requests };
      const given = () => ({ project: app.project, program: one.name, ...chosen }), missing = el("div", { role: "alert" });
      const box = check(t("judge.installed.yes", { program: one.title, maker: one.maker }), false, () => missing.replaceChildren()), tick = box.querySelector("input"), again = () => { tick.checked = false; };
      const pick = (label, name, choices) => field(label, select(choices, String(chosen[name]), { on: { change: (e) => { chosen[name] = name === "requests" ? Number(e.target.value) : e.target.value; again(); seen.open = false; } } }));
      const seen = details(t("judge.send.text"), () => { const node = el("div"); const fill = () => { if (seen.open) { node.replaceChildren(busy(t("app.working"))); preview(app, "judge.first", given(), node); } }; seen.addEventListener("toggle", fill); fill(); return node; });
      inside.replaceChildren(el("div", { class: "judge-picks" }, pick(t("judge.send.choose"), "model", models.map((x) => [x, x])), one.efforts.length ? pick(t("judge.installed.effort"), "effort", one.efforts.map((x) => [x, t(`judge.effort.${x}`)])) : null, pick(t("judge.installed.requests"), "requests", REQUESTS.map((x) => [String(x), app.number(x)]))),
        facts([[t("judge.send.who"), [el("strong", {}, el("bdi", {}, one.maker)), el("div", { class: "muted" }, t("judge.installed.who"))]], [t("judge.send.sources"), told.sources.map((x, n) => [n ? " · " : "", el("bdi", {}, x)])], [t("judge.send.what"), t("judge.send.what.is")], [t("judge.send.not"), t("judge.send.not.is")],
          [t("judge.send.cost"), t("judge.installed.plan", { program: one.title })]]),
        seen, box, missing, row(primary(t("judge.installed.go", { program: one.title }), app.attempt(async () => {
          if (!tick.checked) { missing.replaceChildren(state("warn", t("judge.send.yes.needed"))); tick.focus(); return; }
          await app.start("judge.allow", given(), { title: t("judge.saving"), quiet: true });
          await run(app, { name: one.name });
        }))), muted(t("judge.installed.days", { days: app.number(told.days) })));
    };
    draw(text(t("judge.installed.about")), ready.length > 1 ? field(t("judge.installed.program"), select(ready.map((x) => [x.name, x.title]), one.name, { on: { change: (e) => { one = ready.find((x) => x.name === e.target.value); form(); } } })) : el("p", {}, t("judge.installed.program"), ": ", el("strong", {}, el("bdi", {}, one.title))), inside, others);
    form();
  }
  if (allowed) draw(text(t("judge.installed.allowed", { program: allowed.title, date: allowed.agreed.slice(0, 10) })), facts([[t("judge.send.who"), el("bdi", {}, allowed.receiver)], [t("judge.send.choose"), el("bdi", {}, allowed.model)], [t("judge.installed.left"), app.number(allowed.calls)], [t("judge.send.until"), allowed.until.slice(0, 10)]]),
    row(primary(t("judge.installed.go", { program: allowed.title }), act.model(allowed)), button(t("judge.installed.change"), app.attempt(ask)), button(t("judge.installed.forbid"), act.forbid(allowed), { class: "link" })));
  return { node: box_, begin: () => (allowed ? null : ask()) };
}
const neither = (app, act) => el("section", { class: "judge-other" }, head(app.t("judge.other")), el("ul", { class: "rows" }, el("li", {}, row(to(app.t("judge.self"), review(app)), el("span", { class: "muted" }, app.t("judge.self.about")))), el("li", {}, row(to(app.t("judge.model.how"), `${place(app)}/model`), el("span", { class: "muted" }, app.t("judge.model.how.about")))), el("li", {}, row(button(app.t("judge.off"), act.off, { class: "link" }), el("span", { class: "muted" }, app.t("judge.off.about"))))));

// What the AI found ----------------------------------------------------------------------------------------------------
const open = (app, one) => to(app.t("judge.piece"), `${review(app)}/${one.piece}`, { "aria-label": `${app.t("judge.piece")}: ${one.text}` });
// One cause with its gravest place. The other places stand behind a fold, because the same thing thirty times is one thing.
function cause(app, group, done) {
  const t = app.t, [first, ...rest] = group.shown, short = (x) => el("li", {}, row(at(app, x), open(app, x)), quote(x.text, x.language ? { lang: x.language } : {}));
  return el("article", { class: "card judge-cause" }, headed(app, first), group.cause ? el("h3", {}, el("bdi", {}, group.cause)) : null, group.places > 1 ? el("p", { class: "muted" }, t("judge.places", { count: app.number(group.places) })) : null, sides(app, first), told(app, first),
    rest.length ? details(t("judge.places.more", { count: app.number(group.places - 1) }), el("ul", { class: "rows" }, rest.map(short)), group.places > group.shown.length ? muted(t("judge.places.rest", { count: app.number(group.places - group.shown.length) })) : null) : null,
    first.person ? row(open(app, first)) : deciding(app, first, done, open(app, first), rest.filter((x) => x.agree && !x.person)));
}
async function found(app, now, done) {
  const t = app.t;
  if (!now.on || !now.judged) return [];
  const wrong = (await app.ask("judge.answers", { project: app.project, which: "wrong", limit: FEW })), count = now.answers;
  const lines = (name, some) => (some.some((x) => count[x]) ? [head(t(`judge.${name}`)), el("ul", { class: "rows judge-calm" }, some.filter((x) => count[x]).map((x) => el("li", {}, row(el("span", {}, `${t(`judge.which.${x}`)}: ${app.number(count[x])}`), el("span", { class: "gap" }), to(t("judge.show"), listed(app, x), { "aria-label": `${t("judge.show")}: ${t(`judge.which.${x}`)}` })))))] : null);
  return [head(t("judge.answers")), wrong.groups.length ? [el("h3", {}, t("judge.which.wrong"), " · ", t("judge.causes", { causes: app.number(wrong.causes), places: app.number(wrong.places) })), muted(t("judge.which.wrong.about")), wrong.settled ? el("p", {}, t("judge.settled", { done: app.number(wrong.settled), whole: app.number(wrong.causes) })) : null, wrong.groups.map((x) => cause(app, x, done)), wrong.causes > wrong.groups.length ? row(to(t("judge.answers.all", { count: app.number(wrong.causes) }), listed(app, "wrong"))) : null] : text(t("judge.answers.none")),
    lines("more", MORE), lines("calm", CALM), muted(t("judge.answers.scope"))];
}

async function main(root, app) {
  const t = app.t, given = { project: app.project };
  let now = await status(app), turn = 0, looking = null;
  const top = el("section", { class: "card judge-head" }), extra = el("div"), ways = el("div"), below = el("div"), rest = el("div");
  const again = () => app.go(place(app));
  const turned = (on) => app.attempt(() => flip(app, on, () => { if (root.isConnected) again(); }));
  const act = { on: turned(true), off: turned(false), model: (x) => app.attempt(() => run(app, x)),
    forbid: (x) => app.attempt(async () => { await app.start("judge.forbid", { project: app.project, program: x.program }, { title: t("judge.saving"), quiet: true }); app.say(t("judge.installed.forbidden", { program: x.title })); if (root.isConnected) again(); }) };
  const draw = () => { top.replaceChildren(...head_(app, now, act).flat(Infinity).filter(Boolean)); extra.replaceChildren(...notes(app, now).filter(Boolean)); };
  root.append(title(t("judge.title")), text(t("judge.lead")), top, extra, ways, below, rest);
  // While an agent works, there is nothing to choose, so its answers stand first. Only they are moved, and whoever uses the choice stays in it.
  const order = () => (standing(now) === "working" ? ways.before(below) : ways.after(below));
  order();
  draw();
  if (now.on && now.checked && now.left) {
    let prepared;
    try { prepared = (await app.ask("judge.text", { ...given, language: app.language })).result; } catch (problem) { if (problem.kind) throw problem; prepared = { problem: problem.message }; }
    const here = installed(app, now, act);
    ways.replaceChildren(el("div", { class: "cards judge-ways" }, here.node, own(app, prepared), usable(now).length ? model(app, now, act) : null));
    looking = here.begin();
  }
  const show = async () => below.replaceChildren(...(await found(app, now, anew)).flat(Infinity).filter(Boolean));
  rest.append(...(now.on && now.checked ? [neither(app, act)] : []), el("p", { class: "judge-texts" }, to(t("judge.texts"), "/agents"), " ", el("span", { class: "muted" }, t("judge.texts.about"))));
  const anew = async () => { now = await status(app); draw(); await show(); }; // A person decided, so the numbers are others.
  if (now.on && now.judged) below.replaceChildren(head(t("judge.answers")), busy(t("app.working"))); // The head already says that there are answers.
  await Promise.all([show(), looking]);
  // Counts by itself. Answers that a person reads below stay where they are, and one line offers the new ones.
  async function count() {
    if (!root.isConnected || turn < 0) return;
    const began = Date.now();
    if (!document.hidden) try {
      const before = now;
      now = await status(app);
      if (!root.isConnected) return;
      if (standing(now) !== standing(before) && !now.left) { again(); return; } // Everything was judged, so the page becomes the one with the answers.
      if (now.judged !== before.judged || standing(now) !== standing(before) || now.refused.count !== before.refused.count) { if (standing(now) !== standing(before)) order(); draw(); if (!below.contains(document.activeElement) && !below.querySelector("details[open]")) await show(); }
    } catch (problem) { console.warn(problem); if (!problem.kind) extra.replaceChildren(muted(t("judge.unread"))); }
    later(began);
  }
  function later(began = Date.now()) { if (now.on && now.checked && now.left) setTimeout(count, Math.min(LATE, Math.max(SOON, (Date.now() - began) * 5))); }
  later();
}

// The answers of one kind ------------------------------------------------------------------------------------------------
async function answers(root, app, which) {
  const t = app.t, chosen = KINDS.includes(which) ? which : "wrong", given = { project: app.project, which: chosen };
  const pick = select(KINDS.map((x) => [x, t(`judge.which.${x}`)]), chosen, { on: { change: (e) => app.go(listed(app, e.target.value)) } });
  const told = el("p", { role: "status" });
  const list = paged({ size: SIZE, label: t(`judge.which.${chosen}`), draw: (x) => cause(app, x, () => list.again()), none: () => empty(t("judge.empty"), t("judge.empty.about"), to(t("judge.back"), place(app))),
    load: async (skip, limit) => { const got = await app.ask("judge.answers", { ...given, skip, limit }); told.textContent = t("judge.causes", { causes: app.number(got.causes), places: app.number(got.places) }); return { rows: got.groups, total: got.causes }; } });
  root.append(back(t("judge.back"), place(app)), title(t(`judge.which.${chosen}`)), text(t(`judge.which.${chosen}.about`)), el("div", { class: "filters" }, el("label", {}, el("span", {}, t("judge.which")), pick)), told, list);
  await list.ready;
}

// The model that KazProof asks itself ---------------------------------------------------------------------------------------
async function run(app, one) {
  const t = app.t, project = app.project;
  try {
    const done = await app.start("judge.run", { project: app.project, model: one.name }, { title: t("judge.model.running") }), told = done.outcome.result, used = told.usage;
    const spent = !used ? "" : used.currency ? t("judge.model.used", { calls: app.number(used.calls), cost: `${used.cost} ${used.currency}` }) : t("judge.model.used.free", { calls: app.number(used.calls) });
    app.say([told.stopped ? t("judge.model.unfinished") : t("judge.model.ended", { count: app.number(told.stored) }), spent, told.stopped ? app.parts.sentence(told.stopped) : "", !told.stopped && told.left.total ? t("judge.model.rest", { count: app.number(told.left.total) }) : "", told.kept_back.length ? t("judge.model.kept", { names: told.kept_back.slice(0, NAMED).map((x) => `\u2068${x}\u2069`).join(app.language === "ar" ? "، " : ", ") + (told.kept_back.length > NAMED ? " …" : "") }) : ""].filter(Boolean).join(" "), told.stopped ? "warn" : "ok");
  } catch (problem) {
    if (problem.kind === "gone" || problem.kind === "earlier") throw problem;
    app.say(problem.code === 130 ? t("judge.model.stopped") : `${t("judge.model.unfinished")} ${app.parts.sentence(problem.message)}`, "warn");
  } finally { ended.set(project, new Date().toISOString()); }
  app.go(place(app));
}
async function terms(root, app) {
  const t = app.t, now = await app.ask("judge.models", { project: app.project }), found = usable(now);
  root.append(back(t("judge.back"), place(app)));
  if (!found.length) { root.append(title(t("judge.permit.title")), text(t("judge.permit.about")), ...now.models.filter((x) => !x.program).map((x) => el("p", {}, state("warn", t("judge.send.ended", { name: x.name })))), permit(app, now)); return; }
  let one = found[0];
  const inside = el("div");
  const draw = () => {
    const missing = el("div", { role: "alert" }), box_ = check(t("judge.send.yes", { name: one.name }), Boolean(one.agreed), () => missing.replaceChildren()), tick = box_.querySelector("input");
    const seen = details(t("judge.send.text"), () => { const node = el("div", {}, busy(t("app.working"))); preview(app, "judge.preview", { project: app.project, model: one.name }, node); return node; });
    inside.replaceChildren(facts([
      [t("judge.send.who"), [el("strong", {}, el("bdi", {}, one.name)), " · ", el("bdi", {}, one.model), el("div", {}, one.address ? el("code", { dir: "ltr" }, one.address) : t("judge.send.program"))]],
      [t("judge.send.what"), t("judge.send.what.is")], [t("judge.send.sources"), one.sources.map((x, n) => [n ? " · " : "", el("bdi", {}, x)])], [t("judge.send.not"), t("judge.send.not.is")],
      one.retention ? [t("judge.send.kept"), el("span", { dir: "auto" }, one.retention)] : null,
      [t("judge.send.cost"), [one.currency ? t("judge.send.cost.most", { most: one.cost, spent: one.spent, currency: one.currency }) : t("judge.send.cost.none"), " ", t("judge.send.calls", { count: app.number(one.calls) })]], [t("judge.send.until"), one.until.slice(0, 10)]]),
    seen, box_, missing, el("div", { class: "foot" }, button(t("judge.cancel"), () => app.go(place(app))), primary(t("judge.model.go"), app.attempt(async () => {
      if (!tick.checked) { missing.replaceChildren(state("warn", t("judge.send.yes.needed"))); tick.focus(); return; }
      await app.start("judge.agreed", { project: app.project, model: one.name, terms: one.terms }, { title: t("judge.saving"), quiet: true });
      await run(app, one);
    }))));
  };
  root.append(title(t("judge.send.title")), text(t("judge.send.lead")), found.length > 1 ? field(t("judge.send.choose"), select(found.map((x) => [x.name, x.name]), one.name, { on: { change: (e) => { one = found.find((x) => x.name === e.target.value); draw(); } } })) : "", inside);
  draw();
}
async function preview(app, action, given, node) {
  try {
    const { text: said } = await app.ask(action, given);
    if (!said) { node.replaceChildren(muted(app.t("judge.send.nothing"))); return; }
    const place_ = el("textarea", { class: "judge-text", rows: 16, readonly: true, spellcheck: "false", dir: "auto" });
    place_.value = said;
    node.replaceChildren(field(app.t("judge.send.text.label"), place_));
  } catch (problem) { node.replaceChildren(app.parts.refusal(problem.message)); }
}
function permit(app, now) {
  const t = app.t, lines = el("textarea", { class: "judge-text", rows: 18, readonly: true, spellcheck: "false", dir: "ltr" });
  lines.value = now.lines;
  return el("div", {}, el("ol", { class: "judge-permit" }, el("li", {}, t("judge.permit.step.open"), el("div", { class: "command" }, el("code", { dir: "ltr" }, now.place), copy(now.place))), el("li", {}, t("judge.permit.step.add"), field(t("judge.permit.lines"), lines), row(copy(now.lines))), el("li", {}, t("judge.permit.step.key")), el("li", {}, t("judge.permit.step.back"))));
}

async function show(root, app, rest) {
  root.classList.add("judge");
  const [word, which] = rest.split("/");
  if (word === "answers") return answers(root, app, which);
  return word === "model" ? terms(root, app) : main(root, app);
}
export const pages = [{ path: "/project/:project/judge", title: "judge.title", icon: "agent", project: true, show }];
