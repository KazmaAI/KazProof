// What stands today where an earlier audit had read a sentence. Every page that shows an old sentence takes this from here, so that none of them tells it as the text of today.
import { answer, by } from "./judged.js";
import { el, muted, quote, row, spot, tag, text } from "./parts.js";

const TONES = { stands: "medium", unread: "low", changed: "info", gone: "info" };
export const became = (app, kind) => tag(app.t(`earlier.became.${kind}`), TONES[kind]);
// `now` is the part `today` of an answer. A sentence that still stands there needs no words.
export const about = (app, now) => app.t(`earlier.today.${now.became === "changed" ? (now.text ? (now.corrected ? "corrected" : now.near ? "near" : now.valued ? "valued" : "line") : "changed") : now.unmapped ? "unmapped" : now.became === "unread" && now.text ? "longer" : now.became}`, { line: now.line ? app.number(now.line) : "" });
export function standing(app, now, given = {}) {
  if (!now || now.became === "stands") return null;
  return el("div", { class: "k-today" }, text(about(app, now)), now.text ? quote(now.text.replaceAll("\uFFFC", "[…]"), given) : null);
}
// What the documents that decide say today about the same place. It points there, and nobody judges anything.
export function decides(app, found) {
  if (!found) return null;
  const t = app.t, words = found.says === "words", side = (x) => [quote(x.text.replaceAll("\uFFFC", "[…]"), { lang: x.language }), el("p", { class: "muted" }, spot(x.place))];
  return el("div", { class: "k-today" }, found.who ? el("p", {}, by(app, found.who)) : null, text(t(words ? "earlier.decides.words" : `earlier.decides.${found.says}.${found.old ? "old" : "now"}`)), found.pairs.map((x) => [words ? [el("p", { class: "muted" }, t("earlier.decides.page")), side(x.page)] : null, side(x.governing)]), found.more ? el("p", { class: "muted" }, t("earlier.more", { count: app.number(found.more) })) : null);
}
// What the AI judge or a person says about the sentence that stands there today. Without an answer nobody has judged it.
export function judged(app, found) {
  if (!found) return null;
  const t = app.t;
  return el("div", { class: "k-today", data: { said: found.kind } }, row(by(app, found.who), answer(app, found.verdict)), muted(t(found.old ? "earlier.answer.old" : "earlier.answer.now")), found.reason ? el("p", { dir: "auto" }, found.reason) : null,
    found.proof.slice(0, 3).map((x) => [quote(x.text), el("p", { class: "muted" }, spot(x.file, {}, x.line ? t("judge.line.at", { line: app.number(x.line) }) : x.place || null))]));
}
// Other documents that have the old sentence, for example the same page under a new name.
export const also = (app, places) => (places?.length ? el("p", { class: "muted" }, app.t("earlier.also"), " ", places.map((x, n) => [n ? " · " : "", spot(x)])) : null);
