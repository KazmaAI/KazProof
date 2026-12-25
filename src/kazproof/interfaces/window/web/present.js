// What stands today where an earlier audit had read a sentence. Every page that shows an old sentence takes this from here, so that none of them tells it as the text of today.
import { el, quote, spot, tag, text } from "./parts.js";

const TONES = { stands: "medium", unread: "low", changed: "info", gone: "info" };
export const became = (app, kind) => tag(app.t(`earlier.became.${kind}`), TONES[kind]);
// `now` is the part `today` of an answer. A sentence that still stands there needs no words.
export const about = (app, now) => app.t(`earlier.today.${now.became === "changed" ? (now.text ? (now.corrected ? "corrected" : now.near ? "near" : "line") : "changed") : now.unmapped ? "unmapped" : now.became === "unread" && now.text ? "longer" : now.became}`, { line: now.line ? app.number(now.line) : "" });
export function standing(app, now, given = {}) {
  if (!now || now.became === "stands") return null;
  return el("div", { class: "k-today" }, text(about(app, now)), now.text ? quote(now.text.replaceAll("\uFFFC", "[…]"), given) : null);
}
// Other documents that have the old sentence, for example the same page under a new name.
export const also = (app, places) => (places?.length ? el("p", { class: "muted" }, app.t("earlier.also"), " ", places.map((x, n) => [n ? " · " : "", spot(x)])) : null);
