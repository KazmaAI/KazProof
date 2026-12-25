// Who judged a place, and what the AI said about it. Review, corrections and the page of the AI judge take it from here, so that all of them tell it in the same words.
import { button, card, check, confirm, el, facts, head, known, muted, prompt, quote, row, spot, state, tag, text, to } from "./parts.js";

export const WRONG = ["contradicted", "conflict", "different"];
const GRADES = { Critical: "critical", High: "high", Medium: "medium", Low: "low" };
const MAYBE = { conflict: "conflict", disagreement: "disagreement", contradicted: "contradicted" };
const words = (value) => el("bdi", {}, value);
const marked = (one) => (one.pieces?.length ? one.pieces.map((x) => (x.marked ? el("mark", {}, x.text) : x.text)) : one.text);
export const place = (app) => `/project/${app.project}/judge`;

// Rules only, an AI or a person. The word says it, and the color only helps.
export const by = (app, who) => tag(app.t(`judge.by.${who}`), { rules: "low", ai: "info", person: "good" }[who]);
export const grave = (app, severity) => (severity ? tag(app.t(`judge.severity.${severity}`), GRADES[severity]) : null);
export const answer = (app, verdict) => state(WRONG.includes(verdict) ? "warn" : verdict === "insufficient" ? "off" : "ok", app.t(`judge.verdict.${verdict}`));
// What a rule found is a possibility as long as nobody judged it. `usual` are the words for something that was judged.
export const maybe = (app, one, name, usual) => (one.who === "rules" && name in MAYBE ? app.t(`judge.maybe.${MAYBE[name]}`) : usual);
const RELATED = ["outdated", "disagreement", "stale", "upcoming", "unclear", "qualifier", "basis", "missing", "extra", "order"], SAID = ["supported", "contradicted", "partial", "conflict", "insufficient", "same", "different"];
const said = (app, rules) => app.t("judge.rules", { said: rules?.says === "conflict" && !rules.why?.startsWith("Several") ? app.t("review.relation.conflict") : SAID.includes(rules?.says) ? app.t(`judge.verdict.${rules.says}`) : RELATED.includes(rules?.says) ? app.t(`review.relation.${rules.says}`) : app.t("judge.rules.open") });

// The filter of a list, in the order of the choices.
export const CHOICES = ["waiting", "ai", "disagree", "nothing", "person"];
// Above a list in which rules alone found something: what that means, and who can judge it.
export const waiting = (app, seen) => (seen ? [card(state("warn", app.t("judge.by.rules")), text(app.t("judge.maybe.all")), row(button(app.t("judge.next.go"), () => app.go(place(app)))))] : []);
// After a check the AI looks first. What nobody read and a wrong language come before it, because the AI cannot judge that.
export const first = (seen, next) => next === "judge" && Boolean(seen.judge?.waiting.total);
// How many answers came from whom. Without the AI there is nothing to tell apart.
export const counts = (app, seen) => (seen?.on && (seen.rules || seen.ai || seen.person) ? el("p", { class: "muted" }, ["rules", "ai", "person"].filter((x) => seen[x]).map((x, n) => [n ? " · " : "", app.t(`judge.counts.${x}`, { count: app.number(seen[x]) })])) : null);
export const beside = (app, who) => (who ? ` · ${app.t(`judge.by.${who}`)}` : null);
// The same for one place.
export const guess = (app, one) => (one.who === "rules" ? el("p", { class: "judge-guess" }, app.t("judge.maybe.why"), " ", to(app.t("judge.maybe.go"), place(app))) : null);

// The sentence and what the answer rests on, side by side. The words that decide are marked.
export function sides(app, one) {
  const side = (title, x, role) => el("figure", { class: "judge-side", data: { role } }, el("figcaption", {}, el("strong", {}, title), " ", at(app, x)), quote(marked(x), x.language ? { lang: x.language } : {}));
  return el("div", { class: "judge-sides" }, side(app.t("judge.sentence"), one, "statement"), one.proof.length ? one.proof.map((x) => side(app.t("judge.evidence"), x, "evidence")) : muted(app.t("judge.proof.none")));
}
export const at = (app, x) => spot(x.place ?? x.file, { class: "judge-place" }, x.line && !known(x.place) ? app.t("judge.line.at", { line: app.number(x.line) }) : null);

// Who said it, how grave it is, and when.
export const headed = (app, one) => row(by(app, one.person ? "person" : "ai"), grave(app, WRONG.includes(one.verdict) ? one.severity : ""), answer(app, one.person?.verdict || one.verdict), el("span", { class: "muted" }, t_(app, "by.name"), " ", el("bdi", {}, one.agent || t_(app, "unnamed"))), one.at ? el("span", { class: "muted" }, app.time(one.at)) : null);
const t_ = (app, name) => app.t(`judge.${name}`);
// Why, what has to change, and what the rules had said before. A person who overruled it stands first.
export function told(app, one) {
  const t = app.t, person = one.person;
  return [person ? el("div", {}, el("p", {}, words(person.by), ": ", person.reason ? el("span", { dir: "auto" }, person.reason) : null), muted(t("judge.person.said", { said: t(`judge.verdict.${one.verdict}`) }))) : null,
    facts([one.reason ? [t("judge.reason"), el("span", { dir: "auto" }, one.reason)] : null, WRONG.includes(one.verdict) && one.change ? [t("judge.change"), one.correct ? [t(`judge.change.${one.change}`), " ", spot(one.correct, { class: "judge-place" })] : t(`judge.change.${one.change}`)] : null,
      one.parts?.length ? [t("judge.parts"), el("ul", {}, one.parts.map((x) => el("li", { dir: "auto" }, x.verdict ? [answer(app, x.verdict), " "] : null, x.text)))] : null, one.looked?.length ? [t("judge.looked"), el("ul", {}, one.looked.map((x) => el("li", { dir: "auto" }, x)))] : null,
      one.notes?.length ? [t("judge.notes"), el("ul", {}, one.notes.map((x) => el("li", { dir: "auto" }, x)))] : null]),
    el("p", { class: "muted judge-rules" }, said(app, one.rules))];
}
// Everything that the AI said about one place, and what a person can do with it. `done` is called after a decision.
export const box = (app, one, done) => el("section", { class: "card judge-box", "aria-label": app.t("judge.by.ai") }, headed(app, one), one.cause ? el("h3", {}, el("bdi", {}, one.cause)) : null, sides(app, one), told(app, one), one.person ? null : deciding(app, one, done));

async function named(app) {
  if (app.person) return true;
  const told = await prompt(app.t("judge.name"), app.t("judge.name.about"), [{ name: "person", label: app.t("judge.name.label"), needed: true }], app.t("judge.name.save"), app.t("judge.cancel"));
  if (told) Object.assign(app, await app.ask("person.set", told));
  return Boolean(told);
}
const VERDICTS = ["supported", "contradicted", "insufficient", "conflict"];
// What a person can say against the AI, by what the answer is about.
function others(one) {
  if (one.id.startsWith("comparison:")) return [WRONG.includes(one.verdict) ? "dismiss" : "accept"];
  return VERDICTS.filter((x) => x !== one.verdict && !(x === "conflict" && one.id.startsWith("finding:")));
}
// One click to agree, and one to overrule. Whoever overrules says what is right and why. `others_` are more places with the same cause, to which one click can agree as well.
export function deciding(app, one, done, more = null, others_ = []) {
  const t = app.t, told = el("div", { role: "alert" });
  const save = async (name, given, all = [one]) => {
    told.replaceChildren();
    let saved = 0;
    try { for (const x of all) { await app.start(name, { project: app.project, id: (given.how ?? x.agree) === "confirm" ? x.piece : x.id, seen: x.seen, how: x.agree, ...given }, { title: t("judge.saving"), quiet: true }); saved++; } }
    catch (problem) { console.warn(problem); if (problem.kind) throw problem; told.replaceChildren(state("error", saved ? t("judge.unsaved.some", { done: app.number(saved), whole: app.number(all.length) }) : t("judge.unsaved")), app.parts.program(problem.message)); return; }
    app.say(t("judge.agreed"));
    await done?.();
  };
  const ways = others(one), whole = [one, ...others_];
  const agreeing = (words, all) => button(words, app.attempt(async () => { if (await named(app)) await save("judge.agree", {}, all); }), { title: t("judge.agree.about") });
  const agree = one.agree ? [others_.length ? agreeing(t("judge.agree.all", { count: app.number(whole.length) }), whole) : null, agreeing(t(others_.length ? "judge.agree.one" : "judge.agree"), [one])] : null;
  const other = button(t("judge.overrule"), app.attempt(async () => {
    if (!await named(app)) return;
    const given = await prompt(t("judge.overrule.ask"), [t("judge.overrule.about")], [{ name: "how", label: t("judge.overrule.answer"), needed: true, choices: ways.map((x) => [x, t(`judge.how.${x}`)]) }, { name: "reason", label: t("judge.overrule.reason"), hint: t("judge.overrule.reason.about"), needed: true, area: true }], t("judge.overrule.do"), t("judge.cancel"));
    if (given) await save("judge.overrule", given);
  }));
  return el("div", { class: "judge-decide" }, row(agree, ways.length ? other : null, more), told);
}

// The switch of a project. The program starts nobody and sends nothing when it is on. `after` is called when it was changed.
export async function flip(app, on, after) {
  const t = app.t;
  if (!on && !await confirm(t("judge.off.ask"), t("judge.off.ask.about"), t("judge.off"), t("judge.cancel"))) return false;
  await app.start("judge.switch", { project: app.project, on }, { title: t("judge.switching"), quiet: true });
  app.say(t(on ? "judge.on.done" : "judge.off.done"));
  after?.();
  return true;
}
export function setting(app, on, after) {
  const t = app.t, box_ = check(t("judge.set.label"), on, app.attempt(async (wanted) => { try { if (!await flip(app, wanted, after)) tick.checked = on; } catch (problem) { tick.checked = on; throw problem; } })), tick = box_.querySelector("input");
  return card(head(t("judge.set.title")), box_, text(t(on ? "judge.set.on" : "judge.set.off")), muted(t("judge.set.nothing")), row(to(t("judge.set.go"), place(app))));
}
