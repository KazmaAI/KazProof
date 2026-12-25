// The evidence of a statement, for the area `review`: the list of statements that lack it, and naming it or taking it away. The commands `review link` and `review unlink` decide what is allowed.
import { area, button, choose, details, el, empty, field, head, icon, input, link, muted, paged, primary, prompt, quote, row, select, source as called, state, tabs, tag, text, title, to } from "../parts.js";

export const LACKS = ["evidence", "agrees", "proof"];
const SIZE = 25, FIRST = ["behavior", "measurement", "obligation"]; // sources that usually hold the evidence come first
const ASKS = ["behavior", "obligation", "publication", "measurement"], WAYS = ["quote", "lines", "key", "symbol", "run", "option", "file"], VALUES = ["key", "symbol"];
const NEEDS = ["checkable", "procedure"];

// The list. `kit` holds what the page `review` offers: addresses, the card about changes since the last check, and small parts.
export async function lacking(root, app, chosen, kit) {
  const t = app.t, what = LACKS.includes(chosen.lack) ? chosen.lack : "evidence", notes = el("div");
  let counts, answer, left = 0, same = 0; // agreements that nobody confirmed, and those of them with the same words. What somebody confirmed stays in the list until the next check.
  let stated = 0; // statements without evidence that hold something that can be wrong. They stand first.
  const count = async (x) => { const { total, confirmed = 0, same: equal = 0, stated: heavy = 0 } = (await app.ask("review.lacking", { project: app.project, what: x, limit: 1 })).result; if (x === "agrees") { left = total - confirmed; same = equal; } if (x === "evidence") stated = heavy; return total; };
  try { [counts, answer] = await Promise.all([Promise.all(LACKS.map(count)), app.ask("review.list", { project: app.project, limit: 0 })]); }
  catch (problem) {
    if (!problem.message.includes("kazproof init")) throw problem;
    return root.append(title(t("review.lack")), empty(t("review.never"), t("review.never.about"), to(t("review.overview"), `/project/${app.project}`)));
  }
  const words = input(chosen.find ?? "", { type: "search", dir: "auto", maxlength: 200, on: { input: () => { clearTimeout(pause); pause = setTimeout(() => { chosen.find = words.value.trim(); history.replaceState(history.state, "", `/#${kit.lackAt(app, { ...chosen, lack: what })}`); list.again(0); }, 250); } } });
  let pause;
  let from = 0, shown = [], turn = 0;
  const load = async (skip, limit) => { const mine = ++turn, { statements, total } = (await app.ask("review.lacking", { project: app.project, what, find: words.value.trim(), skip, limit })).result; if (mine === turn) { from = skip; shown = statements.filter((x) => x.agrees_with && !x.agrees_with.confirmed); drawn(); } return { rows: statements, total }; };
  // The sentence of a document that decides that comes closest. It is no evidence, and nobody has to search for it.
  const near = (x) => (x.closest?.text ? el("div", { class: "review-near" }, muted(t("review.lack.closest")), quote(x.closest.pieces ? kit.marked(x.closest.pieces) : x.closest.text, x.closest.language ? { lang: x.closest.language } : {}), el("p", { class: "muted" }, kit.path(`${x.closest.source}/${x.closest.path}${x.closest.line ? `:${x.closest.line}` : x.closest.at ? ` ${x.closest.at}` : ""}`), " · ", t("review.lack.closest.about"))) : null);
  const one = (x, at) => x.agrees_with ? pair(x, at) : el("div", { class: "review-line" }, el("div", { class: "row" }, tag(t(`review.sort.${x.disposition}`), "low"), what === "evidence" && x.evidence ? tag(t("review.lack.named"), "good") : x.agrees_with?.confirmed ? tag(t("review.lack.agrees.confirmed"), "good") : null),
    el("a", { class: "review-open", href: `#${kit.pieceAt(app, x.agrees_with?.comparison ?? x.occurrence, { lack: what, at: String(at), find: words.value.trim() })}` }, kit.words(x.closest?.text ? x.text : kit.clip(x.text))),
    el("p", { class: "muted" }, kit.path(`${x.source}/${x.path}${x.line ? `:${x.line}` : x.at ? ` ${x.at}` : ""}`)), near(x));
  // Two sentences that seem to say the same. Both stand there to their end, because somebody has to compare them.
  const half = (label, x, role) => el("figure", { class: "review-side", data: { role } }, el("figcaption", {}, el("strong", {}, label), " ", kit.path(`${x.source}/${x.path}${x.line ? `:${x.line}` : x.at ? ` ${x.at}` : ""}`)), el("blockquote", { lang: x.language }, el("p", { class: "review-said", dir: "auto" }, kit.marked(x.pieces))));
  const pair = (x, at) => { const other = x.agrees_with; return el("div", { class: "review-line" }, other.confirmed || other.relation === "same" ? el("div", { class: "row" }, other.confirmed ? tag(t("review.lack.agrees.confirmed"), "good") : null, other.relation === "same" ? tag(t("review.lack.agrees.same"), "low") : null) : null,
    el("div", { class: "review-sides" }, half(t("review.side.statement"), x, "statement"), half(t("review.side.governing"), other, "governing")),
    row(el("a", { class: "link review-open", href: `#${kit.pieceAt(app, other.comparison, { lack: what, at: String(at), find: words.value.trim() })}` }, t("review.lack.agrees.open")), other.confirmed ? null : button(t("review.lack.agrees.not"), app.attempt(() => apart(x)), { class: "small", "aria-label": `${t("review.lack.agrees.not")}: ${kit.clip(x.text)}` }))); };
  // The reason of the answer before stands there already, so that nobody writes it for every page of a long list.
  async function asked(way, name, told, about = "") {
    const [last = ""] = kit.recent(app, way), said = await prompt(name, [told, about], [{ name: "reason", label: t("review.reason"), hint: t("review.reason.about"), needed: true, area: true, value: last }], name, t("review.cancel"));
    if (!said || !(await kit.named(app))) return "";
    kit.recent(app, way, said.reason);
    return said.reason;
  }
  async function apart(x) {
    const reason = await asked("dismiss", t("review.lack.agrees.not"), t("review.lack.agrees.not.about"), el("div", {}, [x, x.agrees_with].map((y) => quote(kit.marked(y.pieces), { lang: y.language }))));
    if (!reason) return;
    await app.start("review.dismiss", { project: app.project, id: x.agrees_with.comparison, seen: [x.agrees_with.seen], reason }, { title: t("review.saving"), quiet: true });
    app.say(t("review.lack.agrees.not.done"));
    await again(from);
  }
  async function agree(pairs, next) {
    const values = { count: app.number(pairs?.length ?? same) }, reason = await asked("accept", t(pairs ? "review.lack.agrees.these" : "review.lack.agrees.equal", values), t(pairs ? "review.lack.agrees.ask" : "review.lack.agrees.equal.ask", values));
    if (!reason) return;
    await app.start("review.agree", { project: app.project, reason, ...(pairs ? { pairs } : {}) }, { title: t("review.saving"), quiet: true });
    app.say(t("review.lack.agrees.done"));
    await again(next);
  }
  const ends = el("div", { class: "review-agree" }); // It stands below the pairs, so whoever comes to it had all of them before the eyes.
  async function again(at) { await count("agrees"); await list.again(at); drawn(); }
  function drawn() {
    if (what !== "agrees") return;
    const pairs = shown.map((x) => x.agrees_with.seen);
    ends.replaceChildren(...[muted(t("review.lack.agrees.left", { count: app.number(left) })), row(pairs.length ? primary(t("review.lack.agrees.these", { count: app.number(pairs.length) }), app.attempt(() => agree(pairs, from + SIZE))) : null, same ? button(t("review.lack.agrees.equal", { count: app.number(same) }), app.attempt(() => agree(null, 0))) : null)]);
  }
  const list = paged({ load, draw: one, size: SIZE, label: t("review.lack"), none: () => (words.value.trim() ? empty(t("review.nofit"), t("review.lack.nofit")) : empty(t(`review.lack.${what}.none`), t("review.lack.none.about"), to(t("review.overview"), `/project/${app.project}`))) });
  notes.replaceChildren(...kit.stale(app, answer, () => app.go(kit.lackAt(app, { lack: what }))));
  root.append(el("nav", { class: "review-way" }, to([icon("back", { turns: true }), t("review.list")], `/project/${app.project}/review`)), title(t(what === "evidence" ? "review.lack" : `review.lack.${what}`)), notes,
    tabs(t("review.lack"), LACKS.map((x, n) => [`${t(`review.lack.${x}`)} (${app.number(counts[n])})`, kit.lackAt(app, { lack: x }), x === what])), text(t(`review.lack.${what}.about`)), what === "evidence" && stated ? text(t("review.lack.stated", { count: app.number(stated) })) : "",
    el("div", { role: "search", class: "filters" }, el("label", {}, el("span", {}, t("review.filter.text")), words)), list, ends);
  await list.ready;
  drawn();
}
// The next statement of that list that nobody has named evidence for yet. After the last one it begins at the front.
export async function onward(app, now, chosen, kit) {
  const at = Number(chosen.at) || 0;
  for (const from of at ? [at, 0] : [0]) {
    const { statements } = (await app.ask("review.lacking", { project: app.project, what: chosen.lack, ...(chosen.find ? { find: chosen.find } : {}), skip: from, limit: 200 })).result;
    const here = statements.findIndex((x) => x.occurrence === now.place), next = statements.findIndex((x, n) => n > here && x.occurrence !== now.place && (chosen.lack === "proof" || !x.evidence));
    if (next >= 0) return app.go(kit.pieceAt(app, statements[next].agrees_with?.comparison ?? statements[next].occurrence, { ...chosen, at: String(from + next) }));
  }
  app.go(kit.lackAt(app, { lack: chosen.lack }));
}

// Somebody else was faster. The page then shows the new state and who made it, as after a decision, and keeps the reason that was written.
async function overtaken(app, now, kit, draft = "") {
  let fresh;
  try { fresh = (await app.ask("review.show", { project: app.project, id: now.place })).result; } catch { return false; } // What was refused is said instead.
  if (String(fresh.seen) === String(now.seen)) return false;
  await kit.again({ changed: true, draft });
  return true;
}

// What stands beside a statement: the evidence that is named for it, what the next check makes of it, and the way to name more.
export function evidence(app, now, kit) {
  const t = app.t, place = el("div"), missing = el("div", { role: "alert" });
  const refuse = (key, problem) => { console.warn(problem); missing.replaceChildren(state("error", t(key)), muted(t("review.words")), kit.own(problem.message)); };
  const add = button(t("review.link.add"), () => open(), { class: now.links.length ? "" : "primary" });

  async function open() {
    add.hidden = true;
    missing.replaceChildren();
    place.replaceChildren(await naming(app, now, kit, () => { place.replaceChildren(); add.hidden = false; add.focus(); }));
    place.querySelector("h3")?.focus({ preventScroll: true });
    place.scrollIntoView({ block: "nearest" });
  }
  async function away(x) {
    const said = await prompt(t("review.unlink"), [t("review.unlink.about"), kit.path(x.place)], [{ name: "reason", label: t("review.reason"), hint: t("review.reason.about"), needed: true, area: true }], t("review.unlink"), t("review.cancel"));
    if (!said || !(await kit.named(app))) return;
    missing.replaceChildren();
    try { await app.start("review.unlink", { project: app.project, id: now.place, selector: x.selector, question: x.question, reason: said.reason, seen: now.seen }, { title: t("review.saving"), quiet: true }); }
    catch (problem) { return !missing.isConnected ? app.say(t("review.unlink.not"), "error") : (await overtaken(app, now, kit)) || refuse("review.unlink.not", problem); }
    app.say(t("review.unlink.done"));
    await kit.again("evidence");
  }
  const one = (x) => el("li", {}, el("div", { class: "row" }, el("span", { class: "muted" }, t(`review.question.${x.question}`)), x.role === "context" ? tag(t("review.link.context"), "medium") : null, x.limit ? tag(t(`review.limit.${x.limit}`), "info") : null, x.by === "rule" ? tag(t("review.link.rule"), "low") : null),
    x.side ? kit.side(app, now, x.side) : el("p", {}, kit.path(x.place)), x.unsaid && x.role === "decisive" ? el("div", { class: "review-unsaid" }, state("warn", t("review.link.unsaid")), text(t("review.link.unsaid.about"))) : null, row(button(t("review.unlink"), app.attempt(() => away(x)), { class: "small", "aria-label": `${t("review.unlink")}: ${x.place}` })));
  const needs = NEEDS.includes(now.stated.disposition) || now.stated.disposition === "unclassified";
  return el("section", { class: "review-evidence", "aria-label": t("review.evidence") }, head(t("review.evidence")), now.links.length ? el("ul", { class: "review-links" }, now.links.map(one)) : text(t(needs ? "review.evidence.none" : "review.evidence.needless")),
    outlook(app, now, kit), now.equal > 1 ? muted(t("review.link.equal", { count: app.number(now.equal) })) : null, missing, row(add), place);
}

// The program says this with the documents as they were read last. The check itself decides.
function outlook(app, now, kit) {
  const t = app.t;
  if (!now.links.length) return now.decisions.length ? el("div", { class: "card review-note" }, state("off", t("review.outlook")), text(t("review.outlook.none"))) : null;
  const told = (x) => now.known(x) ? [text(now.known(x))] : [];
  const one = (x) => {
    const key = x.waits ? "person" : x.verdict, good = !x.waits && x.verdict === "supported";
    return el("div", {}, state(good ? "ok" : "warn", `${t(`review.question.${x.question}`)}: ${x.waits ? t("review.outlook.waits") : t(`review.verdict.${x.verdict}`)}`), text(t(`review.outlook.${key}`)),
      x.set_aside.length ? text(t("review.outlook.aside", { count: app.number(x.set_aside.length) })) : null, x.decision && !good ? row(to(t("review.outlook.decide"), kit.pieceAt(app, x.decision, kit.chosen))) : null, x.reason ? details(t("review.outlook.why"), told(x.reason), muted(t("review.words")), kit.own(x.reason)) : null);
  };
  return el("div", { class: "card review-note", data: { outlook: "" } }, el("h3", {}, t("review.outlook")), now.outlook.map(one), muted(t("review.outlook.about")));
}

// The form. First the file, then the place in it, then why.
async function naming(app, now, kit, close) {
  const t = app.t, own = now.sides[0], given = { limit: "", way: "" };
  const { sources } = (await app.ask("review.files", { project: app.project, limit: 1 })).result;
  const usable = sources.filter((x) => x.captured).sort((a, b) => (a.source === own.source) - (b.source === own.source) || (FIRST.indexOf(a.role) + 9) % 9 - (FIRST.indexOf(b.role) + 9) % 9);
  if (!usable.length) return empty(t("review.link.nofiles"), t("review.link.nofiles.about"), button(t("review.cancel"), close));
  const role = (name) => sources.find((x) => x.source === name)?.role;
  let file = null, part = null, saving = false, pause;

  const source = select(usable.map((x) => [x.source, `${called(x.source)} – ${t(`review.role.${x.role}`)}`]), usable[0].source, { on: { change: () => { ask.value = suits(); look.value = ""; pick(null); return files.again(0); } } });
  const suits = () => (ASKS.includes(role(source.value)) ? role(source.value) : "behavior"); // A source answers the question that its role names.
  const look = input("", { type: "search", dir: "auto", maxlength: 200, on: { input: () => { clearTimeout(pause); pause = setTimeout(() => files.again(0), 250); } } });
  const ask = select(ASKS.map((x) => [x, t(`review.question.${x}`)]), suits());
  const files = paged({ size: 10, label: t("review.link.file"), none: () => muted(t("review.link.file.none")),
    load: async (skip, limit) => { const { documents, total } = (await app.ask("review.files", { project: app.project, source: source.value, find: look.value.trim(), skip, limit })).result; return { rows: documents, total }; },
    draw: (x) => link(kit.path(x.path), () => pick(x)) });
  const choice = el("div"), rest = el("div", { hidden: true }), parts = el("div"), missing = el("div", { role: "alert" });
  const browse = el("div", {}, field(t("review.link.file"), look, t("review.link.file.about")), files);

  function pick(x) {
    file = x;
    part = null;
    given.way = "";
    browse.hidden = Boolean(x);
    rest.hidden = save.hidden = !x;
    choice.replaceChildren(...(x ? [row(el("strong", {}, kit.path(`${x.source}/${x.path}`)), link(t("review.link.other"), () => { pick(null); look.focus(); }))] : []));
    if (x) { inside(); parts.querySelector("input")?.focus(); }
  }
  // What was read from the file. One part of it is the evidence, or somebody names it in another way.
  function inside() {
    const find = input("", { type: "search", dir: "auto", maxlength: 200, on: { input: () => { clearTimeout(pause); pause = setTimeout(() => list.again(0), 250); } } }), group = `part-${Date.now()}`;
    const list = paged({ size: 50, label: t("review.link.part"), none: () => muted(t(find.value.trim() ? "review.link.part.nofit" : "review.link.part.none")),
      load: async (skip) => { const found = (await app.ask("review.parts", { project: app.project, source: file.source, path: file.path, find: find.value.trim(), skip })).result; return { rows: found.parts, total: found.total ?? 0 }; },
      draw: (x) => el("label", { class: "tick" }, el("input", { type: "radio", name: group, checked: part?.at === x.at && part?.text === x.text && part?.key === x.key, on: { change: () => { part = x; limits.hidden = !given.valued(); } } }), el("span", {}, el("span", { class: "muted" }, spot(x.at)), " ", x.key ? [el("code", { dir: "ltr" }, x.key), " = ", el("code", { dir: "ltr" }, x.text)] : x.symbol ? el("code", { dir: "ltr" }, x.text) : kit.words(x.text))) });
    const exact = input("", { dir: "auto", maxlength: 3000 }), hint = muted("");
    const named = field(t("review.link.exact"), exact), limits = choose(t("review.limit"), ["", "maximum", "minimum"].map((x) => [x, t(`review.limit.${x || "name"}`), x ? undefined : t("review.limit.name.about")]), "", (x) => { given.limit = x; });
    limits.hidden = true;
    given.limit = "";
    given.exact = exact;
    given.valued = () => (given.way ? VALUES.includes(given.way) : Boolean(part?.key || (part?.symbol && part.form === "value")));
    const way = select([["", t("review.way.choose")], ...WAYS.map((x) => [x, t(`review.way.${x}`)])], "", { on: { change: () => {
      given.way = way.value;
      shown.hidden = Boolean(way.value);
      named.hidden = !way.value || way.value === "file";
      hint.textContent = way.value ? t(`review.way.${way.value}.about`) : "";
      limits.hidden = !given.valued();
    } } });
    const shown = el("div", {}, field(t("review.link.find"), find), el("div", { class: "review-parts" }, list));
    named.hidden = true;
    parts.replaceChildren(el("h4", {}, t("review.link.part")), shown, field(t("review.way.by"), way), hint, named, limits);
  }
  const reason = area(kit.draft, { rows: 3, maxlength: 3500, required: true }), context = el("input", { type: "checkbox" });
  const save = primary(t("review.link.save"), () => send(), { hidden: true }), cancel = button(t("review.cancel"), close);
  rest.append(parts, field(t("review.link.question"), ask, t("review.link.question.about")), field(t("review.reason"), reason, t("review.reason.about")), el("label", { class: "tick" }, context, el("span", {}, t("review.link.only"), el("span", { class: "muted" }, " ", t("review.link.only.about")))));

  const spot = (at) => { const line = at.match(/^line (\d+)$/)?.[1]; return line ? t("review.line", { line: app.number(line) }) : kit.path(at); };
  const wrong = (node, key) => { missing.replaceChildren(state("error", t(key))); node?.setAttribute("aria-invalid", "true"); node?.focus(); };
  async function send() {
    if (saving) return;
    for (const x of [look, reason, given.exact]) x?.removeAttribute("aria-invalid");
    if (!file) return wrong(look, "review.link.file.missing");
    // Words that stand in the file more than once do not say which place somebody chose. Its lines do, or its name in a file without lines.
    const lined = part?.repeated && part.lines, way = given.way || (lined ? "lines" : part?.key ? "key" : part?.symbol ? "symbol" : "quote"), what = given.way ? given.exact.value.trim() : lined ? part.lines.join("-") : part?.key ?? part?.symbol ?? part?.text ?? "";
    const at = way === "quote" && !given.way && part?.repeated ? { at: part.at } : {};
    if (!what && way !== "file") return given.way ? wrong(given.exact, "review.link.exact.missing") : wrong(parts.querySelector("input[type=search]"), "review.link.part.missing");
    if (!reason.value.trim()) return wrong(reason, "review.reason.missing");
    missing.replaceChildren();
    saving = true;
    save.disabled = cancel.disabled = true;
    try {
      if (!(await kit.named(app))) return;
      await app.start("review.link", { project: app.project, id: now.place, seen: now.seen, source: file.source, path: file.path, way, ...(way === "file" ? {} : { what }), ...at, ...(given.limit && given.valued() ? { limit: given.limit } : {}), question: ask.value, context: context.checked, reason: reason.value.trim() }, { title: t("review.saving"), quiet: true });
    } catch (problem) {
      console.warn(problem);
      if (!missing.isConnected) return app.say(t("review.link.not"), "error"); // The person went to another page meanwhile.
      if (await overtaken(app, now, kit, reason.value.trim())) return;
      return void missing.replaceChildren(state("error", t(/ places match: /.test(problem.message) ? "review.link.twice" : "review.link.not")), muted(t("review.words")), kit.own(problem.message));
    } finally { saving = false; save.disabled = cancel.disabled = false; }
    app.say(t("review.link.done"));
    await kit.again("evidence");
  }
  return el("form", { class: "review-form", novalidate: true, on: { submit: (event) => event.preventDefault() } }, el("h3", { tabindex: "-1" }, t("review.link.add")), text(t("review.link.about")), field(t("review.link.source"), source), browse, choice, rest, missing, el("div", { class: "row review-ends" }, save, cancel));
}
