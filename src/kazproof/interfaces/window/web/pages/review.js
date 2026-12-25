// The area `review`: what waits for a person, one piece of it with both sides, and the decisions that are possible. The program says what is allowed, and this page only shows it.
import { area, button, copy, details, el, empty, facts, field, foot, head, icon, input, known, link, muted, placed, primary, program, prompt, quote, row, select, sentence, source, spot, state, tag, text, title, to, sense } from "../parts.js";
import * as judged from "../judged.js";
import { about, also, became, decides } from "../present.js";
import { LACKS, evidence, lacking, onward as further } from "./evidence.js";

const FILTERS = ["text", "judged", "kind", "state", "severity", "owner", "language", "source", "document"], MORE = ["owner", "language", "source", "document"], SIZE = 25;
const KINDS = ["finding", "recheck", "undecided", "comparison", "uncertain", "unclassified", "decided"];
const RELATIONS = ["conflict", "outdated", "disagreement", "stale", "upcoming", "unclear", "qualifier", "basis", "missing", "extra", "order"];
const STAGES = ["waiting", "confirmed", "corrected", "deferred", "accepted", "answered", "uncompared", "closed"], SEVERITIES = ["Critical", "High", "Medium", "Low"], OWNERS = ["docs", "product", "publication", "translation", "policy", "unassigned"];
const ASPECTS = new Set(["value", "currency", "code", "polarity", "unit", "scope", "plan", "version", "quantifier", "strength", "condition", "exception", "wording", "step", "edition", "start", "statement", "rate", "date", "period", "clock", "population", "reference", "revision", "ended", "over", "notation", "page", "age",
  "added", "address", "agreement", "comment", "content", "description", "direction", "draft", "error", "fallback", "hidden", "image", "index", "label", "language", "layout", "link", "meaning", "metadata", "missing", "more", "notice", "order", "origin", "placeholder", "plural", "review", "section", "spelling", "stale", "stray", "string",
  "style", "term", "title", "twice", "unread", "untranslated"]);
// The word in an address, and the beginning of the number that belongs to it.
const NUMBERS = { finding: "finding", comparison: "comparison", decision: "decision", statement: "occ", again: "packet" };
const WORDS = { finding: "finding", comparison: "comparison", decision: "decision", occ: "statement", claim: "statement", packet: "again" };
const VERDICTS = ["supported", "contradicted", "insufficient", "conflict"], SORTS = ["checkable", "procedure", "narrative", "example"], TRIAGE = { confirm: "triaged", reopen: "open", defer: "deferred", except: "accepted" };
const ORDER = ["reopen", "confirm", "accept", "dismiss", "withdraw", ...VERDICTS, "except", "defer", "assign", ...SORTS, "remove"];
const APART = { finding: ["contradicted", "insufficient", "conflict", "assign"] }; // They stand behind a fold, because they are seldom needed.
const WALK = ["lack", "at", "find"]; // the list of statements without evidence, the place in it, and the words that were looked for
const SEVERAL = 50, KEPT = 3, LONG = 220;

const base = (app) => `/project/${app.project}/review`;
const read = (query) => Object.fromEntries([...new URLSearchParams(query)].filter(([name, value]) => (FILTERS.includes(name) || WALK.includes(name) || (name === "page" && Number(value) > 1)) && value));
const written = (chosen) => new URLSearchParams(Object.entries(chosen).filter(([, value]) => value)).toString();
const lackAt = (app, { lack, find = "" }) => `${base(app)}/evidence/${lack}${find ? `/${written({ find })}` : ""}`;
const listAt = (app, chosen) => { if (chosen.lack) return lackAt(app, chosen); const query = written(chosen); return query ? `${base(app)}/list/${query}` : base(app); };
const pieceAt = (app, ident, chosen = {}) => { const query = written({ ...chosen, page: "" }); return `${base(app)}/${WORDS[ident.split(":")[0]] ?? "finding"}/${ident}${query ? `/${query}` : ""}`; };
const asked = (app, chosen) => ({ project: app.project, ...Object.fromEntries(FILTERS.filter((x) => chosen[x]).map((x) => [x, x === "text" ? chosen[x] : [chosen[x]]])) });
const clip = (value, size = LONG) => { const one = value.replace(/\s+/g, " ").trim(); return one.length > size ? `${one.slice(0, size)}…` : one; };
const gaps = (value) => (value ?? "").replaceAll("\uFFFC", "[…]"); // what a program puts into a sentence
const words = (value, given = {}) => el("span", { dir: "auto", ...given }, gaps(value));
const ours = (app, value) => app.language === "ar" && /[\u0621-\u064a]/.test(sentence(value)); // It has words of this window, which stand before the English ones.
const own = (value) => program(value); // The sentences of the program are in English. Words of this page always stand before them.
const path = (value, line) => spot(value, { class: "review-place" }, line);
const lined = (app, line, at) => (at ? [" · ", path(at)] : line ? [" · ", app.t("review.line", { line: app.number(line) })] : null); // A PDF has pages and no lines.
const aspect = (app, name) => app.t(`review.aspect.${ASPECTS.has(name) ? name : "other"}`);
const tongue = (app, name) => { try { return new Intl.DisplayNames([app.language], { type: "language" }).of(name) ?? name; } catch { return name; } };
const called = (app, item) => (item.relation && RELATIONS.includes(item.relation) ? judged.maybe(app, item, item.relation, app.t(`review.relation.${item.relation}`)) : item.page && item.kind === "finding" ? app.t("review.pages") : app.t(`review.kind.${item.kind}`));
const grave = (app, severity) => tag(app.t(`review.severity.${severity}`), severity.toLowerCase());

// The list ---------------------------------------------------------------------------------------------
async function list(root, app, query) {
  const t = app.t, chosen = read(query), selects = new Map();
  let turn = 0, pause, first = null;
  const notes = el("div"), told = el("p", { class: "muted", role: "status" }), lines = el("div", { class: "review-list" }), pages = el("nav", { class: "pages", "aria-label": t("review.parts") });
  const start = primary(t("review.start"), () => app.go(pieceAt(app, first, chosen))), end = foot(start);
  const changed = (name, value) => {
    if (value) chosen[name] = value; else delete chosen[name];
    delete chosen.page;
    history.replaceState(history.state, "", `/#${listAt(app, chosen)}`); // Going back finds the filters again, and the focus stays where it is.
    return load();
  };
  const search = input(chosen.text ?? "", { type: "search", dir: "auto", maxlength: 200, on: { input: () => { clearTimeout(pause); pause = setTimeout(() => changed("text", search.value.trim()), 250); } } });
  const clear = link(t("review.clear"), () => { search.value = ""; for (const name of FILTERS) delete chosen[name]; search.focus(); return changed("text", ""); });
  const one = (name) => {
    const node = select([["", ""]], "", { on: { change: () => changed(name, node.value) } });
    selects.set(name, node);
    return el("label", {}, el("span", {}, t(`review.filter.${name}`)), node);
  };
  const more = details(t("review.filter.more"), el("div", { class: "filters" }, MORE.map(one)));
  more.open = MORE.some((x) => chosen[x]);
  const oldest = row(to(t("review.oldlist"), `/project/${app.project}/earlier`));
  oldest.hidden = true;
  root.append(title(t("review.title")), muted(t("review.about")), oldest, notes,
    el("div", { role: "search", "aria-label": t("review.filters") }, el("div", { class: "filters" }, el("label", {}, el("span", {}, t("review.filter.text")), search), ["kind", "state", "severity", "judged"].map(one), clear), more), told, lines, pages, end);
  await load();

  function choices(name, counts) {
    const known = { judged: judged.CHOICES, kind: [...KINDS, ...RELATIONS], state: STAGES, severity: SEVERITIES, owner: OWNERS }[name] ?? Object.keys(counts).sort();
    const label = { judged: (x) => t(`judge.which.${x}`), kind: (x) => (KINDS.includes(x) ? t(`review.kind.${x}`) : `– ${t(`review.relation.${x}`)}`), state: (x) => t(`review.stage.${x}`), severity: (x) => t(`review.severity.${x}`), owner: (x) => t(`review.owner.${x}`), language: (x) => tongue(app, x), source, document: placed }[name] ?? ((x) => x);
    const here = known.filter((x) => counts[x] || x === chosen[name]);
    if (chosen[name] && chosen[name] !== "all" && !here.includes(chosen[name])) here.push(chosen[name]);
    const all = Object.values(counts).reduce((x, y) => x + y, 0), number = (x) => ` (${app.number(counts[x] ?? 0)})`;
    if (name === "state") return [["", chosen.judged ? t("review.all") : t("review.stage.waiting") + number("waiting")], ...here.filter((x) => x !== "waiting").map((x) => [x, label(x) + number(x)]), ["all", `${t("review.all")} (${app.number(all)})`]];
    return [["", t("review.all")], ...here.map((x) => [x, label(x) + number(x)])];
  }
  async function load() {
    const mine = ++turn, page = Number(chosen.page) || 1;
    lines.setAttribute("aria-busy", "true");
    let answer;
    try { answer = await app.ask("review.list", { ...asked(app, chosen), skip: (page - 1) * SIZE, limit: SIZE }); }
    catch (problem) {
      if (!problem.message.includes("kazproof init")) throw problem;
      answer = { result: { items: [], found: 0, waiting: 0, counts: {}, evaluated: null, standing: null }, diagnostics: [{ reason: "missing" }] };
    }
    if (mine !== turn) return;
    const { items, found, waiting, counts, standing, evaluated, earlier } = answer.result, last = Math.max(1, Math.ceil(found / SIZE));
    if (page > last) { chosen.page = last > 1 ? String(last) : ""; return load(); }
    lines.removeAttribute("aria-busy");
    for (const [name, node] of selects) {
      const all = choices(name, counts[name] ?? {});
      node.replaceChildren(...all.map(([key, label]) => el("option", { value: key }, label)));
      node.value = chosen[name] ?? "";
      node.parentNode.hidden = all.length < (name === "judged" ? 2 : 3) && !chosen[name] && name !== "state";
    }
    more.hidden = MORE.every((x) => selects.get(x).parentNode.hidden);
    clear.hidden = !FILTERS.some((x) => chosen[x]);
    const over = answer.diagnostics.some((x) => x.reason === "outdated" && /\bstatements\b/.test(x.detail)) && evaluated && !items.length && !waiting && !FILTERS.some((x) => chosen[x]); // Everything has a decision, and only a check tells what follows from it.
    notes.replaceChildren(...stale(app, answer, () => load()), ...judged.waiting(app, answer.result.judge && items.some((x) => x.who === "rules")));
    first = items[0]?.id;
    oldest.hidden = !earlier;
    end.hidden = !items.length;
    told.replaceChildren(evaluated ? el("span", {}, [t("review.found", { count: app.number(found) }), t("review.waiting", { count: app.number(waiting) }), t("review.checked", { date: evaluated.slice(0, 10) })].join(" · ")) : "");
    lines.replaceChildren(items.length ? el("ul", { class: "rows", "aria-label": t("review.title") }, items.map((x, n) => el("li", {}, x.state === "waiting" && x.stage !== items[n - 1]?.stage ? el("h3", { class: "review-stage" }, t(`review.stage_.${x.stage}`)) : null, line(app, x, chosen)))) : none(evaluated, waiting, counts, standing, over));
    const step = (label, name, number, off) => (off ? el("span", { class: "muted" }, label) : to(name === "back" ? [icon(name, { turns: true }), label] : [label, icon(name, { turns: true })], listAt(app, { ...chosen, page: number > 1 ? String(number) : "" })));
    pages.hidden = last < 2;
    pages.replaceChildren(step(t("review.before"), "back", page - 1, page < 2), el("p", { class: "muted" }, t("review.page", { page: app.number(page), pages: app.number(last) })), step(t("review.after"), "next", page + 1, page >= last));
  }
  // A confirmed difference is a finding only after a check. This begins one and ends where that finding is corrected, so nobody has to look for it.
  function settled() {
    return empty(t("review.none"), t("review.none.next"), primary(t("review.none.go"), app.attempt(async () => {
      await app.start("review.check", { project: app.project }, { title: t("review.checking") });
      if (root.isConnected) app.go(`/project/${app.project}/correct`);
    })), to(t("review.overview"), `/project/${app.project}`));
  }
  function none(evaluated, waiting, counts, standing, over) {
    if (!evaluated) return empty(t("review.never"), t("review.never.about"), to(t("review.overview"), `/project/${app.project}`));
    if (waiting || FILTERS.some((x) => chosen[x])) return empty(t("review.nofit"), t("review.nofit.about"), button(t("review.clear"), () => clear.click()));
    const later = counts.state?.confirmed ?? 0, open = [["agreeing", standing?.agreeing], ["unlinked", standing?.unlinked], ["unproven", (standing?.verdicts?.insufficient ?? 0) + (standing?.verdicts?.partial ?? 0) - (standing?.undecided ?? 0)], ["unfound", standing?.unfound], ["unread", (standing?.unread_pages ?? 0) + (standing?.partial_pages ?? 0)], ["confirmed", later]].filter(([, n]) => n);
    const lead = { agreeing: "agrees", unlinked: "evidence", unproven: "proof" };
    return el("div", {}, over ? settled() : empty(t("review.none"), t("review.none.about"), to(t("review.overview"), `/project/${app.project}`), later ? to(t("review.tocorrect"), `/project/${app.project}/correct`) : null),
      open.length ? [head(t("review.open")), facts(open.map(([name, n]) => [lead[name] ? to(t(`review.open.${name}`), lackAt(app, { lack: lead[name] })) : t(`review.open.${name}`), app.number(n)]))] : null);
  }
}

// One entry of the list. What a document says stands in the link, because that is what somebody looks for.
function line(app, item, chosen) {
  const t = app.t, said = item.page ? item.shown || item.against?.text : item.text;
  return el("div", { class: "review-line" },
    el("div", { class: "row" }, item.severity ? grave(app, item.severity) : null, tag(called(app, item), item.kind === "finding" ? "low" : "decide"), item.who ? judged.by(app, item.who) : null, item.state === "waiting" ? null : tag(t(`review.stage.${item.state}`), "good"), item.earlier ? tag(t("review.earlieraudit"), "info") : null, item.number ? el("span", {}, el("span", { class: "muted" }, t("review.oldnumber")), " ", el("bdi", {}, item.number)) : null, item.became ? became(app, item.became) : null,
      item.suggestions ? tag(t(item.disputed ? "review.disputed" : "review.suggested"), "info") : null, item.aspects.length ? el("span", { class: "muted" }, item.aspects.slice(0, 3).map((x) => aspect(app, x)).join(app.language === "ar" ? "، " : ", ")) : null),
    el("a", { class: "review-open", href: `#${pieceAt(app, item.id, chosen)}` }, said ? words(clip(said)) : t("review.whole")),
    item.became && item.became !== "stands" && item.today ? el("p", {}, el("span", { class: "muted" }, t("review.nowthere")), " ", words(clip(item.today))) : null,
    item.against?.text && said !== item.against.text ? el("p", {}, el("span", { class: "muted" }, t("review.against")), " ", words(clip(item.against.text))) : null,
    el("p", { class: "muted" }, path(item.place), item.against ? [" · ", path(item.against.place)] : null, item.places > 1 ? ` · ${t("review.places", { count: app.number(item.places) })}` : null, item.by && item.state !== "waiting" ? [" · ", person(app, item.by)] : null));
}

// What the last check does not know yet, with the button that takes it into account.
const isOutdated = (answer) => answer.diagnostics.some((x) => x.reason === "outdated");
function stale(app, answer, after) {
  if (!isOutdated(answer)) return [];
  const t = app.t;
  return [el("div", { class: "card review-note" }, state("off", t("review.outdated")), text(t("review.outdated.about")), row(button(t("review.again"), app.attempt(async () => { await app.start("review.check", { project: app.project }, { title: t("review.checking") }); await after(); }))))];
}
const person = (app, name) => (name && name !== "operator" ? words(name) : app.t("review.nobody"));

// One piece --------------------------------------------------------------------------------------------
async function piece(root, app, ident, chosen, kept = null) {
  const t = app.t, back = () => to([icon("back", { turns: true }), t("review.list")], listAt(app, chosen));
  let answer;
  try { answer = await app.ask("review.show", { project: app.project, id: ident }); }
  catch (problem) {
    if (problem.kind || problem.code === 4) throw problem;
    return root.replaceChildren(title(t("review.title")), empty(t("review.gone"), t("review.gone.about"), back()));
  }
  const now = answer.result;
  now.known = await app.known([...now.differences.filter((x) => FIXED.has(x.aspect)).flatMap((x) => [x.other, x.governing]), ...now.points.map((x) => x.told), now.reason, now.suggested_fix, now.cause?.title, ...(now.outlook ?? []).map((x) => x.reason)]);
  const place = (await app.ask("review.list", { ...asked(app, chosen), limit: 0, around: now.id })).result, { at, before, after } = place.around;
  const again = (more = null) => piece(root, app, ident, chosen, more === "evidence" ? null : more).then(() => {
    root.querySelector("h1")?.focus({ preventScroll: true });
    if (more === "evidence") root.querySelector(".review-evidence")?.scrollIntoView({ block: "start" });
  });
  const stated = now.kind === "unclassified" && now.sides[0]?.form !== "page"; // It is about one statement and not about an answer.
  const others = now.kind === "finding" ? "finding" : now.kind === "comparison" ? "comparison" : "other", whole = now.sides[0]?.form === "page";
  const name = old(now) ? t("review.old", { number: now.earlier.number }) : now.kind === "finding" && !whole && ["contradicted", "conflict"].includes(now.verdict) ? judged.maybe(app, now, now.verdict, t(`review.type.${now.verdict}`)) : stated && now.state !== "waiting" ? t("review.said") : called(app, { ...now, page: whole });

  const jump = (label, to_, sign) => (to_ ? to(sign === "back" ? [icon("back", { turns: true }), label] : [label, icon("next", { turns: true })], pieceAt(app, to_, chosen)) : null);
  const way = el("nav", { class: "review-way", "aria-label": t("review.way") }, chosen.lack ? to([icon("back", { turns: true }), t("review.lack")], lackAt(app, chosen)) : back(), el("span", { class: "gap" }), jump(t("review.before"), before, "back"), at === null ? null : el("span", { class: "muted" }, t("review.at", { at: app.number(at + 1), count: app.number(place.found) })), jump(t("review.after"), after, "next"));
  const heading = title(name);
  heading.tabIndex = -1;
  const tags = row(now.who && !now.judged ? judged.by(app, now.who) : null, now.severity && !now.judged ? grave(app, now.severity) : null, stated && now.state !== "waiting" ? tag(t(`review.sort.${now.status}`), "low") : tag(t(now.kind === "finding" ? `review.status.${now.status}` : `review.stage.${now.state}`), now.state === "waiting" ? "decide" : "good"), now.earlier ? [tag(t("review.earlieraudit"), "info"), became(app, now.earlier.became)] : null,
    now.owner ? el("span", { class: "muted" }, t("review.owner", { owner: t(`review.owner.${now.owner}`) })) : null, now.question ? el("span", { class: "muted" }, t("review.question", { question: t(`review.question.${now.question}`) })) : null);

  const { node: decide, ending, keys, take } = decision(root, app, now, { chosen, at, before, after, again, outdated: isOutdated(answer) });
  root.replaceChildren(...[way, heading, tags, ...news(app, now, chosen, kept), ...stale(app, answer, again), now.judged ? judged.box(app, now.judged, () => again()) : judged.guess(app, now), now.judged && now.who === "ai" ? null : text(why(app, now, whole)), settled(app, now), now.judged ? details(t("judge.around"), sides(app, now, whole)) : sides(app, now, whole), now.sides.some((x) => x.equal && x.role === "evidence") ? state("off", t("review.equal")) : null, deciding(app, now), differences(app, now, whole), ...places(app, now, chosen), stated ? evidence(app, now, { ...KIT, again, chosen, draft: kept?.draft ?? "" }) : beside(app, now), ...suggestions(app, now),
    decide, explained(app, now), past(app, now), numbers(app, now, others), keys, ending].filter(Boolean));
  if (now.answers.includes(kept?.name)) take(kept.name, kept.values);
}

const isGoing = (now) => now.kind === "finding" && ["confirmed", "corrected"].includes(now.state); // It is decided, and what is left happens elsewhere.
// What the person has to know before anything else: somebody was faster, it is over, or it was answered.
function news(app, now, chosen, kept) {
  const t = app.t, found = [], last = now.history.find((x) => x.person && (kept?.changed || x.about !== "binding")), said = (by, when, reason) => [text([person(app, by), " · ", when ? app.time(when) : ""]), reason ? quote(reason) : null];
  if (kept?.changed) found.push(el("div", { class: "card review-note", role: "alert" }, state("warn", t("review.changed")), text(t("review.changed.about")), ...(last ? said(last.actor, last.at, last.reason) : [])));
  if (now.state === "closed") found.push(el("div", { class: "card review-note" }, state("off", t(now.kind === "finding" ? "review.over" : "review.replaced")), now.status === "withdrawn" && now.note ? [text(t(now.earlier ? "review.over.earlier" : "review.over.why")), quote(now.note)] : null, now.newer.length ? row(now.newer.slice(0, 5).map((x) => to(t("review.newer"), pieceAt(app, x, chosen)))) : null));
  else if (now.state === "uncompared") found.push(el("div", { class: "card review-note" }, state("off", t("review.status.uncompared")), text(t("review.uncompared"))));
  else if (now.kind === "recheck" && now.decided) found.push(el("div", { class: "card review-note" }, state("warn", t("review.earlier", { verdict: t(`review.verdict.${now.verdict}`) })), ...said(now.decided.by, now.decided.at, now.decided.reason)));
  else if (now.state !== "waiting" && last && !kept?.changed) found.push(el("div", { class: "card review-note" }, state("ok", t(now.kind === "comparison" ? `review.done.${now.status}` : now.kind === "finding" ? `review.status.${now.status}` : now.verdict ? `review.verdict.${now.verdict}` : `review.sort.${now.status}`)), ...said(last.actor, last.at, last.reason), now.until ? muted(t("review.until", { date: now.until.slice(0, 10) })) : null));
  if (isGoing(now)) found.push(el("div", { class: "card review-note" }, text(t(`review.goes.${now.state}`)), row(to(t("review.goes"), `/project/${app.project}/correct${now.cause ? `/cause/${now.cause.id}` : ""}`))));
  return found;
}
function why(app, now, whole) {
  const t = app.t;
  if (now.kind === "comparison") return t(RELATIONS.includes(now.relation) ? `review.why.${now.relation}` : "review.why.same");
  if (old(now)) return t(now.status === "withdrawn" ? "review.why.takenback" : now.earlier.became === "stands" ? "review.why.earlier" : `review.why.earlier.${now.earlier.became}`);
  if (now.kind === "finding") return t(whole ? "review.why.pages" : now.verdict === "conflict" ? "review.why.evidence" : now.verdict === "contradicted" ? "review.why.contradicted" : "review.why.settled");
  if (now.kind === "unclassified" && now.state !== "waiting") return t(now.decisions.length ? "review.why.answered" : now.links.length ? "review.why.linked" : ["checkable", "procedure"].includes(now.status) ? "review.why.bare" : "review.why.needless");
  return t(`review.why.${now.kind}`);
}
// An answer is only as good as its evidence, so the way to it is never far.
const beside = (app, now) => (now.kind === "comparison" || now.sides[0]?.form === "page" || now.state === "closed" ? null : row(to(app.t("review.evidence.change"), pieceAt(app, now.place))));

const FIXED = new Set(["value", "currency", "unit", "polarity", "quantifier", "strength", "date", "period", "clock", "rate", "scope", "step", "edition", "start"]); // The program puts these into words. Everything else is taken from the documents.
// An old finding whose sentence is gone can be brought to its end, and the way there is not obvious.
const settled = (app, now) => {
  if (!old(now) || now.state !== "waiting") return null;
  const { became: state_, today: here } = now.earlier, gone = now.answers.includes("remove");
  const way = state_ === "changed" ? (here.near ? "changed" : gone ? "other" : null) : state_ === "gone" ? (gone ? "gone" : null) : state_ === "unread" && here.near ? "longer" : null;
  return way ? muted(app.t(`review.settle.${way}`)) : null;
};
// Only an earlier audit said that this is wrong. No rule and no person here has judged it since, so it is no verdict of today.
const old = (now) => Boolean(now.earlier) && !now.earlier.judged;
const marked = (all) => all.map((x) => (x.marked ? el("mark", {}, gaps(x.text)) : gaps(x.text)));
function before(app, now) {
  const t = app.t, { number, audit, at, pieces, found, fix, places: seen, became: state_, also: others, judged } = now.earlier;
  return el("figure", { class: "review-side", data: { role: "earlier" } }, el("figcaption", {}, el("strong", {}, t("review.side.earlier"))), state_ === "stands" && !judged ? null : [muted(t("review.earlier.read")), quote(marked(pieces), { class: "review-said", lang: now.sides[0].language })],
    found ? [muted(t("review.earlier.found")), quote(gaps(found), { class: "review-said" })] : muted(t("review.earlier.nothing")), fix ? [muted(t("review.earlier.fix")), quote(gaps(fix))] : null, decides(app, now.earlier.decides), also(app, others),
    facts([[t("review.oldnumber"), el("bdi", {}, number)], [t("review.earlier.audit"), words(audit)], at ? [t("review.earlier.at"), at.slice(0, 10)] : null, seen.length ? [t("review.earlier.places"), seen.slice(0, 8).map((x, n) => [n ? " · " : "", spot(x, { class: "review-place" }, null, false)])] : null]), judged ? null : muted(t("review.earlier.unverified")));
}
const bare = (point) => point.kind === "unread"; // It tells what was not compared, and neither page says it.
// Both sides, each with what gives it weight. They stand side by side as long as there is room.
function sides(app, now, whole) {
  const point = whole && now.points.length === 1 && !bare(now.points[0]) ? now.points[0] : null, shown = now.sides.filter((x) => x.role !== "aside");
  return el("div", { class: "review-sides" }, shown.map((x, n) => side(app, now, point && n < 2 ? { ...x, form: "statement", text: n ? point.written : point.shown, line: n ? point.line : point.shown_line, spot: n ? point.at : point.shown_at, pieces: null } : x)), now.earlier ? before(app, now) : shown.length < 2 && now.kind !== "comparison" && now.kind !== "unclassified" ? el("p", { class: "muted" }, app.t("review.noevidence")) : null);
}
// Which of two languages is right. Only a document that decides can tell, and it is named.
function deciding(app, now) {
  const t = app.t, found = now.deciding;
  if (!found || now.state === "closed") return null;
  if (!found.governing.length) return found.asked ? muted(t("review.right.unknown")) : null; // Nobody asks which page is right if one of them is missing.
  const right = { original: 1, version: 0 }[found.right], wrong = now.sides[right === undefined ? -1 : 1 - right];
  return el("div", { class: "review-right" }, text([state(right === undefined ? "warn" : "ok", t(`review.right.${right === undefined ? found.right || "look" : "one"}`)), " ", path(found.governing[0])]), (found.rules ?? []).slice(0, 2).map((x) => quote(gaps(x.text), { lang: x.language })), wrong ? text([t("review.right.correct"), " ", path(wrong.place)]) : null);
}
const exact = (place) => known(place) && / (?:page|slide) \d+ \S|\.xml|; /.test(place); // The words leave a part of it out.
const fits = (now, one) => (now.deciding ? now.deciding[one.role === "statement" ? "version" : "original"] : "");
const part = (now, role) => (now.sides[0].form !== "page" ? role : { statement: "page", evidence: "pair" }[role] ?? role); // A page is no statement.
function side(app, now, one) {
  const t = app.t, much = one.strength, marks = (one.pieces ?? []).filter((x) => x.marked).map((x) => gaps(x.text));
  if (one.today) return elsewhere(app, now, one);
  const around = (all) => (all ?? []).map((x) => el("p", { class: "review-around", dir: "auto" }, gaps(x)));
  const body = one.form === "page" ? null : one.text || one.value !== undefined && one.value !== null
    ? el("blockquote", one.language ? { lang: one.language } : {}, around(one.before), one.text ? el("p", { class: one.form === "value" ? "review-said review-code" : "review-said", dir: one.form === "value" ? "ltr" : "auto" }, one.pieces?.length ? one.pieces.map((x) => (x.marked ? el("mark", {}, gaps(x.text)) : gaps(x.text))) : gaps(one.text)) : null, around(one.after))
    : muted(t(one.read && !["resolved", "moved"].includes(one.read) ? "review.lost" : "review.notext"));
  return el("figure", { class: "review-side", data: { role: one.role } }, el("figcaption", {}, el("strong", {}, now.deciding && one.language ? t("review.side.in", { language: tongue(app, one.language) }) : t(`review.side.${part(now, one.role)}`)), " ", path(one.place, one.spot ? path(one.spot) : one.line ? t("review.line", { line: app.number(one.line) }) : null)),
    row(["fits", "differs"].includes(fits(now, one)) ? tag(t(`review.right.${fits(now, one)}`), fits(now, one) === "fits" ? "good" : "high") : null, much.approval === "unstated" ? null : tag(t(`review.approval.${much.approval}`), much.approval === "approved" ? "good" : "medium"), ["archived", "draft"].includes(one.state) ? tag(t(`review.paper.${one.state}`), "medium") : null, one.found === "missing" ? tag(t("review.notfound"), "high") : null, one.ended ? tag(t(one.ended > now.evaluated ? "review.ends" : "review.ended", { date: one.ended.slice(0, 10) }), "medium") : null),
    body, one.complete === false ? muted(t("review.shortened")) : null, marks.length ? el("p", { class: "review-marked" }, t("review.marked"), " ", marks.slice(0, 8).map((x, n) => [n ? " · " : "", words(x)])) : null,
    facts([exact(one.place) ? [t("review.exact"), el("code", { dir: "ltr", class: "review-place" }, one.place)] : null, one.key ? [t("review.setting"), el("span", {}, el("code", { dir: "ltr" }, one.key), one.value === null || one.value === undefined ? null : [" = ", el("code", { dir: "ltr" }, one.value)])] : null, one.heading?.length ? [t("review.section"), words(one.heading.join(" › "))] : null, one.language ? [t("review.language"), tongue(app, one.language)] : null, much.owner ? [t("review.ownedby"), words(much.owner)] : null,
      much.from ? [t("review.from"), much.from.slice(0, 10)] : null, much.until ? [t("review.to"), much.until.slice(0, 10)] : null, Object.keys(much.holds_for ?? {}).length ? [t("review.holdsfor"), words(Object.entries(much.holds_for).map(([k, v]) => `${k}: ${[v].flat().join(", ")}`).join(" · "))] : null,
      much.captured ? [t("review.read"), app.time(much.captured)] : null, much.revision ? [t("review.version"), el("code", { dir: "ltr", title: much.revision }, much.revision.replace(/^content:/, "").slice(0, 12))] : null]));
}

// A recorded sentence that its page does not have now. What the page says today stands first, and the old words are only told as old ones.
function elsewhere(app, now, one) {
  const t = app.t, here = one.today, around = (all) => all.map((x) => el("p", { class: "review-around", dir: "auto" }, gaps(x))), changed = here.text && now.earlier?.today.text === here.text ? now.earlier.today.pieces : null;
  return el("figure", { class: "review-side", data: { role: one.role } }, el("figcaption", {}, el("strong", {}, t("review.side.today")), " ", path(here.place)),
    el("p", {}, state("warn", about(app, here))), here.text ? el("blockquote", one.language ? { lang: one.language } : {}, around(here.before), el("p", { class: "review-said", dir: "auto" }, changed ? marked(changed) : gaps(here.text)), around(here.after)) : null,
    now.earlier && one.role === "statement" ? null : [muted(t("review.recorded")), quote(gaps(one.text), one.language ? { lang: one.language } : {})],
    facts([one.language ? [t("review.language"), tongue(app, one.language)] : null, one.strength.captured && (here.text || here.became !== "unread") ? [t("review.read"), app.time(one.strength.captured)] : null]));
}

// What differs, in a table for two statements and one after the other for two pages.
function differences(app, now, whole) {
  const t = app.t;
  if (whole) {
    if (now.points.length < 2) return now.points[0]?.told ? el("div", {}, noted(app, now, now.points[0])) : null;
    const one = (x) => el("li", {}, row(grave(app, x.severity), tag(aspect(app, x.kind), "low"), x.open ? tag(t("review.notcompared"), "medium") : null), !bare(x) && (x.shown || x.written) ? el("div", { class: "review-pair" }, el("div", {}, el("span", { class: "muted" }, t("review.side.page"), lined(app, x.shown_line, x.shown_at)), x.shown ? quote(gaps(x.shown)) : muted(t("review.notext"))), el("div", {}, el("span", { class: "muted" }, t("review.side.pair"), lined(app, x.line, x.at)), x.written ? quote(gaps(x.written)) : muted(t("review.notext")))) : null, noted(app, now, x));
    return el("section", {}, head(t("review.differences", { count: app.number(now.points.length) })), el("ul", { class: "rows" }, now.points.slice(0, 10).map(one)), now.points.length > 10 ? details(t("review.moredifferences", { count: app.number(now.points.length - 10) }), () => el("ul", { class: "rows" }, now.points.slice(10).map(one))) : null);
  }
  const all = now.differences.filter((x) => x.aspect !== "edition" && x.aspect !== "start");
  const since = now.since ? muted(t(now.relation === "upcoming" ? "review.changes" : now.relation === "stale" ? "review.overon" : "review.changed.on", { date: now.since.slice(0, 10) })) : null;
  if (now.relation === "basis") return el("section", {}, text(t("review.lacks")), el("ul", {}, all.map((x) => el("li", {}, aspect(app, x.aspect)))));
  if (["missing", "extra", "order", "stale"].includes(now.relation)) return el("section", {}, now.page ? text([t(now.relation === "missing" ? "review.notin" : "review.otherin"), " ", path(now.page)]) : null, now.relation === "extra" || now.relation === "order" ? all.map((x) => (x.other ? quote(x.other) : null)) : null, since);
  if (!all.length) return since;
  const first = now.sides.find((x) => x.role !== "statement")?.role ?? "governing", cell = (x, y) => (x ? words((FIXED.has(y) && now.known(x)) || x) : el("span", { class: "muted" }, t("review.notstated")));
  return el("section", {}, el("div", { class: "scroll" }, el("table", { class: "review-table" }, el("caption", {}, t("review.differs")), el("thead", {}, el("tr", {}, el("td"), el("th", { scope: "col" }, t("review.side.statement")), el("th", { scope: "col" }, t(`review.side.${first}`)))),
    el("tbody", {}, all.map((x) => el("tr", {}, el("th", { scope: "row" }, aspect(app, x.aspect)), el("td", {}, cell(x.other, x.aspect)), el("td", {}, cell(x.governing, x.aspect))))))), since);
}
const noted = (app, now, point) => [now.known(point.told) ? el("p", {}, now.known(point.told)) : null, el("p", { class: "review-noted" }, el("span", { class: "muted" }, app.t("review.noted")), " ", words(point.told, { lang: "en" }))];

function places(app, now, chosen) {
  if ((now.in_places ?? 1) < 2) return [];
  const t = app.t;
  return [details(t("review.inplaces", { count: app.number(now.in_places) }), muted(t("review.inplaces.about")), el("ul", {}, now.places.map((x) => el("li", {}, el("a", { class: "link", href: `#${pieceAt(app, x.decision, chosen)}` }, path(x.place)), " · ", t(x.became ? `earlier.became.${x.became}` : `review.verdict.${x.verdict}`)))), now.in_places > SEVERAL ? muted(t("review.places.more", { count: app.number(now.in_places - SEVERAL) })) : null)];
}
// What a model said. It stands apart, and nothing here can turn it into a decision.
function suggestions(app, now) {
  const t = app.t;
  if (!now.suggestions.length) return [];
  return [el("section", { class: "card review-suggested" }, head(t("review.suggestion")), text(t("review.suggestion.about")), now.disputed ? state("warn", t("review.disputed")) : null, now.suggestions.map((x) => el("div", {}, row(tag(t(!x.answer ? "review.noanswer" : VERDICTS.includes(x.answer) ? `review.verdict.${x.answer}` : `review.sort.${x.answer}`), "info"), el("span", { class: "muted" }, words(`${x.provider} ${x.model ?? ""}`))), x.reason ? (sentence(x.reason) === x.reason ? quote(x.reason) : text(sentence(x.reason))) : null)))];
}

// The decision -------------------------------------------------------------------------------------------
const recent = (app, name, add) => {
  const key = `review.reasons.${app.project}.${name}`, all = JSON.parse(sessionStorage.getItem(key) || "[]");
  if (add) sessionStorage.setItem(key, JSON.stringify([add, ...all.filter((x) => x !== add)].slice(0, KEPT)));
  return all;
};
// The action behind each answer, and what it is about.
function deed(now, name, more) {
  if (VERDICTS.includes(name)) return ["review.decide", { id: now.kind === "finding" && now.points.length ? now.id : now.decision ?? now.place, verdict: name }]; // One difference of two pages says nothing about the others.
  if (SORTS.includes(name)) return ["review.classify", { id: now.place, as: name }];
  if (name in TRIAGE || name === "assign") return ["review.triage", { id: now.id, ...(name in TRIAGE ? { status: TRIAGE[name] } : {}), ...more }];
  return [`review.${name}`, { id: name === "remove" ? now.place : now.id }];
}
async function named(app) {
  if (app.person) return true;
  const said = await prompt(app.t("review.name"), app.t("review.name.about"), [{ name: "person", label: app.t("review.name.label"), needed: true }], app.t("review.name.save"), app.t("review.cancel"));
  if (said) Object.assign(app, await app.ask("person.set", said));
  return Boolean(said);
}
function decision(root, app, now, { chosen, at, before, after, again, outdated }) {
  const t = app.t, all = ORDER.filter((x) => now.answers.includes(x)), over = now.kind === "finding" && now.state === "closed", apart = (over ? [] : APART[now.kind] ?? []).filter((x) => all.includes(x)), main = all.filter((x) => !apart.includes(x));
  const buttons = new Map(), form = el("form", { class: "review-form", novalidate: true, hidden: true, on: { submit: (event) => { event.preventDefault(); save(false); } } }), missing = el("div", { role: "alert" }), busy = el("p", { class: "muted", role: "status" });
  const kind = over ? "other" : now.kind === "finding" ? "finding" : now.kind === "comparison" ? (now.sides.length > 1 ? "comparison" : "alone") : "other";
  const SAYS = { "alone.dismiss": "review.effect.alone.dismiss", "finding.supported": "review.effect.finding.supported", "finding.contradicted": "review.effect.finding.contradicted", "finding.insufficient": "review.effect.finding.insufficient", "finding.conflict": "review.effect.finding.conflict" };
  let current = "", fields = {}, saving = false;
  const one = (name, number) => {
    const node = button([el("strong", {}, el("kbd", { class: "review-key", hidden: !single() }, app.number(number)), t(`review.say.${name}`)), el("span", {}, t(SAYS[`${kind}.${name}`] ?? `review.effect.${name}`))], () => take(name), { class: "review-answer", "aria-pressed": "false" });
    buttons.set(name, node);
    return node;
  };
  const refused = new Map(); // each reason once, with everything that it stands in the way of
  for (const [x, reason] of Object.entries(now.refused).sort(([x], [y]) => ORDER.indexOf(x) - ORDER.indexOf(y))) refused.set(reason, [...(refused.get(reason) ?? []), t(`review.say.${x}`)]);
  const node = el("section", { class: "review-decide", "aria-label": t("review.decision") }, head(t("review.decision")), now.settles > 1 ? muted(t("review.settles.every", { count: app.number(now.settles) })) : null, all.length ? [text(t(`review.settles.${now.kind === "unclassified" && all.includes("narrative") && now.state !== "waiting" ? "said" : over || isGoing(now) ? "decided" : now.kind === "comparison" && !now.answers.includes("accept") && now.state === "waiting" ? "alone" : now.kind}`)), el("div", { class: "review-answers" }, main.map((x, n) => one(x, n + 1))),
    apart.length ? details(t("review.otheranswers"), el("div", { class: "review-answers" }, apart.map((x, n) => one(x, main.length + n + 1)))) : null] : text(t(now.state === "closed" || !refused.size ? "review.noanswers" : outdated ? "review.blocked" : "review.barred")), form,
    refused.size ? details(t("review.refused"), [...refused.keys()].every((x) => ours(app, x)) ? null : muted(t("review.words")), el("ul", {}, [...refused].map(([reason, names]) => el("li", {}, el("strong", {}, names.join(app.language === "ar" ? "، " : ", ")), own(reason))))) : null);

  const quick = (now.kind === "unclassified" && now.state !== "waiting" ? [] : main.slice(0, 2)).map((x) => button(t(`review.say.${x}`), () => take(x), { class: "review-quick", hidden: true }));
  const next = primary(t("review.save.next"), () => save(false)), stay = button(t("review.save.stay"), () => save(true)), cancel = button(t("review.cancel"), () => drop());
  const skip = button([t(now.links?.length ? "review.after" : "review.skip"), icon("next", { turns: true })], app.attempt(() => onward())), ending = foot(next, stay, cancel, skip, ...quick.slice().reverse());
  // The answers stand below both sides, which can be long. As long as they are out of sight, the first ones wait at the lower edge.
  let sight = true;
  const near = () => { for (const x of quick) x.hidden = sight || Boolean(current); };
  if (quick.length) new IntersectionObserver((all) => { sight = all.at(-1).isIntersecting; near(); }, { rootMargin: "0px 0px -80px 0px", threshold: 0.9 }).observe(buttons.get(main[0]));
  for (const x of [next, stay, cancel]) x.hidden = true;
  ending.prepend(busy);

  function drop() {
    const had = buttons.get(current);
    current = "";
    form.hidden = true;
    for (const x of buttons.values()) x.setAttribute("aria-pressed", "false");
    for (const x of [next, stay, cancel]) x.hidden = true;
    skip.hidden = false;
    near();
    had?.focus();
  }
  function take(name, values = {}) {
    if (saving) return;
    const said = fields.reason?.value ?? "";
    current = name;
    for (const [key, x] of buttons) { x.setAttribute("aria-pressed", String(key === name)); if (key === name) x.closest("details")?.setAttribute("open", ""); }
    fields = { reason: area(values.reason ?? said, { rows: 3, maxlength: 3500, required: true, on: { keydown: (event) => { if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) { event.preventDefault(); save(false); } } } }) };
    const used = recent(app, name), parts = [];
    if (["except", "defer"].includes(name)) { fields.until = input(values.until ?? "", { type: "date", min: now.until_after, required: name === "except" }); parts.push(field(t(name === "except" ? "review.until.needed" : "review.until.wish"), fields.until, t("review.until.about"))); }
    if (["confirm", "assign"].includes(name)) {
      fields.owner = select(OWNERS.map((x) => [x, t(`review.owner.${x}`)]), values.owner ?? now.owner);
      fields.severity = select(SEVERITIES.map((x) => [x, t(`review.severity.${x}`)]), values.severity ?? now.severity);
      parts.push(el("div", { class: "review-two" }, field(t("review.filter.owner"), fields.owner), field(t("review.filter.severity"), fields.severity)));
      if (name === "assign") { fields.impact = area(values.impact ?? now.impact, { rows: 2, maxlength: 2000 }); parts.push(field(t("review.impact"), fields.impact, t("review.impact.about"))); }
    }
    parts.push(field(t("review.reason"), fields.reason, t("review.reason.about")));
    if (used.length) parts.push(el("div", { class: "row" }, el("span", { class: "muted" }, t("review.reasons")), used.map((x) => button(words(clip(x, 60)), () => { fields.reason.value = x; fields.reason.focus(); }, { class: "small" }))));
    if (now.together > 1 && name === "accept") parts.unshift(muted(t("review.together", { count: app.number(now.together) })));
    missing.replaceChildren();
    form.replaceChildren(el("h3", {}, t(`review.say.${name}`)), ...parts, missing);
    form.hidden = false;
    for (const x of [next, stay, cancel]) x.hidden = false;
    skip.hidden = true;
    near();
    (fields.until?.required ? fields.until : fields.reason).focus({ preventScroll: true });
    form.scrollIntoView({ block: "nearest" });
  }
  function lacks() {
    for (const x of Object.values(fields)) x.removeAttribute("aria-invalid");
    const wrong = (x, told) => { x.setAttribute("aria-invalid", "true"); missing.replaceChildren(state("error", told)); x.focus(); return true; };
    if (fields.until && (fields.until.required || fields.until.value) && (!fields.until.value || fields.until.value < now.until_after)) return wrong(fields.until, t("review.until.missing", { date: now.until_after }));
    if (!fields.reason.value.trim()) return wrong(fields.reason, t("review.reason.missing"));
    missing.replaceChildren();
    return false;
  }
  async function save(staying) {
    if (saving || !current || lacks()) return;
    let known = false;
    saving = true; // Two clicks are one decision, also while a name is asked.
    try { known = await named(app); } finally { saving = false; }
    if (!known) return;
    const name = current, values = Object.fromEntries(Object.entries(fields).map(([key, x]) => [key, x.value.trim()])), more = {};
    for (const key of ["owner", "severity", "impact"]) if (values[key] && values[key] !== now[key]) more[key] = values[key];
    if (values.until) more.until = values.until;
    if (name === "assign" && !Object.keys(more).length) return void missing.replaceChildren(state("error", t("review.same")));
    const [action, given] = deed(now, name, more), lock = (yes) => { saving = yes; for (const x of [next, stay, cancel, ...buttons.values()]) x.disabled = yes; };
    lock(true);
    busy.textContent = t("review.saving");
    const late = setTimeout(() => { busy.textContent = t("review.saving.waits"); }, 2500);
    try { await app.start(action, { project: app.project, ...given, seen: now.seen, reason: values.reason }, { title: t("review.saving"), quiet: true }); }
    catch (problem) {
      console.warn(problem);
      const fresh = await app.ask("review.show", { project: app.project, id: now.id }).catch(() => null);
      if (!root.isConnected) return app.say(t("review.notsaved"), "error");
      if (fresh && String(fresh.result.seen) !== String(now.seen)) return again({ changed: true, name, values });
      // Another answer came before this one, and the program first has to look what follows from it. The way there stands here, and what was written stays.
      const early = /kazproof watch/.test(problem.message) ? button(t("review.again"), app.attempt(async () => { await app.start("review.check", { project: app.project }, { title: t("review.checking") }); await again({ name, values }); })) : null;
      return void missing.replaceChildren(state("error", t(early ? "review.notsaved.first" : "review.notsaved")), early ? row(early) : own(problem.message));
    } finally { clearTimeout(late); busy.textContent = ""; lock(false); }
    recent(app, name, values.reason);
    app.say(t("review.saved", { decision: t(`review.say.${name}`) }));
    document.querySelector("#said .note .link")?.before(to(t("review.saved.show"), pieceAt(app, now.id, chosen)));
    if (!root.isConnected) return;
    try { await (staying ? again() : onward()); }
    catch (problem) { console.warn(problem); app.say(t("review.onward"), "error"); }
  }
  // The piece that stands at the same place of the list now. After the last one it begins at the front, and an empty list says what that means.
  async function onward() {
    if (chosen.lack) return further(app, now, chosen, KIT);
    for (const from of at ? [at, 0] : [0]) {
      const { items } = (await app.ask("review.list", { ...asked(app, chosen), skip: from, limit: 2 })).result, found = items.find((x) => x.id !== now.id);
      if (found) return app.go(pieceAt(app, found.id, chosen));
    }
    app.go(listAt(app, chosen));
  }

  // Keys. Single letters are off until somebody wants them, because they are in the way of dictation and of some screen readers.
  const box = el("input", { type: "checkbox", checked: single(), on: { change: () => { localStorage.setItem("review.keys", box.checked ? "yes" : ""); for (const x of node.querySelectorAll(".review-key")) x.hidden = !box.checked; } } });
  const key = (...names) => names.map((x, n) => [n ? " + " : "", el("kbd", {}, x)]);
  const keys = details(t("review.keys"), text(t("review.keys.about")), facts([[key("Ctrl", "Enter"), t("review.save.next")]]), el("label", { class: "tick" }, box, el("span", {}, t("review.keys.single"))), facts([[key("1"), t("review.keys.answer")], [key("N"), t("review.after")], [key("P"), t("review.before")], [key("L"), t("review.list")]]));
  const press = (event) => {
    if (!root.isConnected) return document.removeEventListener("keydown", press);
    if (!single() || saving || event.ctrlKey || event.altKey || event.metaKey || event.repeat || document.querySelector("dialog[open]") || event.target.closest?.("input, select, textarea")) return;
    const number = event.code.match(/^(?:Digit|Numpad)([1-9])$/)?.[1], go = { KeyN: after && pieceAt(app, after, chosen), KeyP: before && pieceAt(app, before, chosen), KeyL: listAt(app, chosen) }[event.code];
    const name = number && [...main, ...apart][number - 1];
    if (name) { event.preventDefault(); take(name); } else if (go) { event.preventDefault(); app.go(go); }
  };
  if (root.keys) document.removeEventListener("keydown", root.keys);
  document.addEventListener("keydown", root.keys = press);
  return { node, ending, keys, take };
}
const single = () => localStorage.getItem("review.keys") === "yes";

// How it was found, what happened to it, and its number -----------------------------------------------------
function explained(app, now) {
  const t = app.t, stated = now.stated, aside = now.sides.filter((x) => x.role === "aside"), more = [...stated.conditions, ...stated.exceptions];
  return details(t("review.explain"), text(t(`review.sure.${now.sure}`)), facts([now.rule ? [t("review.rule"), words(now.rule)] : null, now.kind === "comparison" || now.sides[0]?.form === "page" ? null : [t("review.sort"), t(`review.sort.${stated.disposition}`)], more.length ? [t("review.onlyif"), words(more.join(" · "))] : null,
    now.cause ? [t("review.cause"), words(now.known(now.cause.title) || now.cause.title)] : null, now.suggested_fix ? [t("review.fix"), words(now.known(now.suggested_fix) || now.suggested_fix)] : null, now.impact ? [t("review.impact"), words(sentence(now.impact), { dir: sense(sentence(now.impact)) })] : null, now.evaluated ? [t("review.checkedon"), now.evaluated.slice(0, 10)] : null]),
  now.cause ? row(to(t("review.tocause"), `/project/${app.project}/correct`)) : null, now.reason && now.sure !== "person" ? (now.sure === "earlier" ? quote(now.reason) : [ours(app, now.reason) ? null : muted(t("review.words")), own(now.reason)]) : null, aside.length ? [head(t("review.aside")), text(t("review.aside.about")), aside.map((x) => el("div", {}, path(x.place), x.text ? quote(clip(x.text)) : null, x.set_aside ? own(x.set_aside) : null))] : null);
}
function past(app, now) {
  const t = app.t, what = (x) => x.about === "binding" ? [t(`review.linked.${x.now.role ?? "none"}`), path(x.place)] : Object.entries(x.now).filter(([, value]) => value).map(([name, value]) => (name === "impact" ? words(sentence(value), { dir: sense(sentence(value)) }) : t(name === "verdict" ? `review.verdict.${value}` : name === "severity" ? `review.severity.${value}` : name === "owner" ? `review.owner.${value}` : name === "disposition" ? `review.sort.${value}` : x.about === "comparison" ? `review.done.${value}` : x.about === "packet" ? "review.kind.recheck" : `review.status.${value}`)));
  // Whoever brought in an earlier audit did not decide what it says.
  const by = (x) => (x.operation === "import" ? (now.earlier ? t("review.past.earlier", { audit: now.earlier.audit }) : t("review.earlieraudit")) : x.person ? person(app, x.actor) : "KazProof");
  const one = (x) => { const said = what(x), brought = x.operation === "import"; return el("li", {}, el("p", {}, app.time(x.at), " · ", el("strong", {}, by(x)), " · ", said.length ? said.map((y, n) => [n ? " · " : "", y]) : t("review.kept"), brought ? el("span", { class: "muted" }, " · ", t("review.past.brought", { person: x.actor })) : null), x.person && x.reason && !brought ? quote(sentence(x.reason)) : null); };
  const node = details(t("review.history", { count: app.number(now.history.length) }), now.history.length ? el("ol", { class: "rows review-past" }, now.history.map(one)) : muted(t("review.history.none")));
  node.open = now.history.some((x) => x.person);
  return node;
}
const numbers = (app, now, others) => el("div", { class: "row review-number" }, el("span", { class: "muted" }, app.t(`review.number.${others}`)), el("code", { dir: "ltr" }, now.id), copy(now.id));

const KIT = { clip, words, own, path, side, named, stale, lackAt, pieceAt, marked, recent };

async function show(root, app, rest) {
  const [word, first = "", second = ""] = rest.split("/");
  if (word === "evidence") return lacking(root, app, { ...read(second), lack: LACKS.includes(first) ? first : LACKS[0] }, KIT);
  if (!word || word === "list") return list(root, app, first);
  const ident = decodeURIComponent(first);
  return piece(root, app, ident.includes(":") ? ident : `${NUMBERS[word] ?? word}:${ident}`, read(second));
}
export const pages = [{ path: "/project/:project/review", title: "review.title", project: true, show }];
