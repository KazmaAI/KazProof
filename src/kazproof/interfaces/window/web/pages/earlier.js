// The findings of an earlier audit by their old numbers, with what became of each. The program compares the words, and beside it stands what the AI judge or a person says about the sentence of today.
import { el, empty, input, muted, paged, primary, quote, row, select, spot, state, tag, text, title, to } from "../parts.js";
import { also, became, decides, judged, standing } from "../present.js";

const KINDS = ["stands", "unread", "changed", "gone"], ANSWERS = ["wrong", "unsure", "right", "nobody"], SIZE = 25;
const GRADES = { Critical: "critical", High: "high", Medium: "medium", Low: "low" };
const base = (app) => `/project/${app.project}/earlier`;

async function show(root, app, rest) {
  const t = app.t, chosen = Object.fromEntries([...new URLSearchParams(rest)].filter(([name, value]) => ["text", "became", "answer", "audit"].includes(name) && value));
  const words = input(chosen.text ?? "", { type: "search", dir: "auto", maxlength: 200 }), which = select([["", t("earlier.all")]], ""), said = select([["", t("earlier.all")]], ""), audits = select([["", t("earlier.all")]], ""), told = el("p", { class: "muted", role: "status" });
  let pause, list = null;
  const asked = () => ({ project: app.project, ...(words.value.trim() ? { text: words.value.trim() } : {}), ...(chosen.became ? { became: [chosen.became] } : {}), ...(chosen.answer ? { answer: [chosen.answer] } : {}), ...(chosen.audit ? { audit: chosen.audit } : {}) });
  const changed = () => {
    chosen.text = words.value.trim();
    const query = new URLSearchParams(Object.entries(chosen).filter(([, value]) => value)).toString();
    history.replaceState(history.state, "", `/#${base(app)}${query ? `/${query}` : ""}`); // Going back finds the same list again.
    return list.again(0);
  };
  words.addEventListener("input", () => { clearTimeout(pause); pause = setTimeout(changed, 250); });
  which.addEventListener("change", () => { chosen.became = which.value; return changed(); });
  said.addEventListener("change", () => { chosen.answer = said.value; return changed(); });
  audits.addEventListener("change", () => { chosen.audit = audits.value; return changed(); });
  const first = (await app.ask("review.earlier", { project: app.project, limit: 1 })).result;
  root.append(title(t("earlier.title")));
  if (!Object.keys(first.audits).length) { root.append(empty(t("earlier.none"), t("earlier.none.about"), to(t("earlier.import"), `/import/${app.project}`))); return; }
  const load = async (skip, limit) => {
    const answer = await app.ask("review.earlier", { ...asked(), skip, limit }), { findings, total, counts, answers } = answer.result;
    const fill = (list_, kinds, found, name, one) => {
      const all = Object.values(found).reduce((x, y) => x + y, 0);
      list_.replaceChildren(...[["", `${t("earlier.all")} (${app.number(all)})`], ...kinds.filter((x) => found[x] || x === one).map((x) => [x, `${t(`${name}.${x}`)} (${app.number(found[x] ?? 0)})`])].map(([value, label]) => el("option", { value }, label)));
      list_.value = one ?? "";
    };
    fill(which, KINDS, counts, "earlier.became", chosen.became);
    fill(said, ANSWERS, answers, "earlier.answer", chosen.answer);
    told.textContent = t("earlier.found", { count: app.number(total) });
    return { rows: findings, total };
  };
  audits.replaceChildren(...[["", t("earlier.all")], ...Object.keys(first.audits).map((x) => [x, x])].map(([value, label]) => el("option", { value }, label)));
  audits.value = chosen.audit ?? "";
  const lost = first.unmapped ? el("div", { class: "card" }, state("warn", t("earlier.unmapped", { count: app.number(first.unmapped) })), text(t("earlier.unmapped.about")), row(to(t("earlier.import"), `/import/${app.project}`))) : null;
  list = paged({ load, draw: (x) => line(app, x), size: SIZE, label: t("earlier.title"), none: t("earlier.nofit") });
  root.append(text(t("earlier.about")), muted(t("earlier.judges")), ...(lost ? [lost] : []),
    el("div", { role: "search", class: "filters" }, el("label", {}, el("span", {}, t("earlier.search")), words), el("label", {}, el("span", {}, t("earlier.became")), which), el("label", {}, el("span", {}, t("earlier.answer")), said), Object.keys(first.audits).length > 1 ? el("label", {}, el("span", {}, t("earlier.audit")), audits) : null), told, list,
    el("div", { class: "foot" }, primary(t("earlier.review"), () => app.go(`/project/${app.project}/review/list/kind=finding`))));
}

// One old finding. Its number and its title come from the earlier audit, so they are only text.
function line(app, x) {
  const t = app.t, place = (p) => el("div", { class: "earlier-place" }, el("p", {}, spot(p.place), x.places.length > 1 ? [" ", became(app, p.became)] : null), el("p", { class: "muted" }, t("earlier.read")), quote(p.said, { lang: p.language }), standing(app, p.today, { lang: p.language }), decides(app, p.decides), judged(app, p.answer), also(app, p.also));
  return el("div", { class: "earlier-line" }, row(el("strong", { class: "earlier-number" }, el("bdi", {}, x.number)), became(app, x.became), tag(t(`review.severity.${x.severity}`), GRADES[x.severity]), tag(t(`review.status.${x.status}`), x.state === "waiting" ? "decide" : "good")),
    el("h2", {}, el("a", { class: "link", href: `#/project/${app.project}/review/finding/${x.id}` }, el("bdi", {}, x.title))), x.found ? el("p", {}, el("span", { class: "muted" }, t("earlier.said")), " ", el("bdi", {}, x.found)) : null, x.places.slice(0, 5).map(place), x.places.length > 5 ? muted(t("earlier.more", { count: app.number(x.places.length - 5) })) : null);
}
export const pages = [{ path: "/project/:project/earlier", title: "earlier.title", hidden: true, project: true, show }];
