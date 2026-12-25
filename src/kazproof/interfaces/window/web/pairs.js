// Which documents belong together in two languages: the numbers, a few examples and what is left over. A new check and the settings show the same.
import { details, el, facts, head, muted, source, state } from "./parts.js";
import { plain } from "./picker.js";

const tongue = (app, tag) => { try { return new Intl.DisplayNames([app.language], { type: "language" }).of(tag); } catch { return tag; } };
const path = (name, source, more) => el("bdi", { dir: "ltr" }, plain(`${name(source)}/${more}`));
const listed = (rows, name) => el("ul", { class: "k-paths" }, rows.map((x) => el("li", {}, path(name, x.source, x.path))));

// `found` is what the program tells: `languages` with one line for each language, `rows` with one for each pair of folders. `name` says how a source is called here.
export function told(app, found, name = source) {
  const said = (key, values) => app.t(`pairs.${key}`, values), n = (x) => app.number(x);
  return [...found.languages.map((x) => {
    const main = tongue(app, x.original), other = tongue(app, x.language), rows = found.rows.filter((r) => r.language === x.language).flatMap((r) => r.examples.map((e) => [r, e])).slice(0, 4);
    return el("section", { class: "k-pairs" }, head(said("title", { first: main, second: other })),
      facts([[said("all", { language: main }), n(x.originals)], [said("both", { language: other }), n(x.paired)], [said("without", { language: other }), n(x.without)], x.alone ? [said("alone", { language: other }), n(x.alone)] : null]),
      rows.length ? el("div", { class: "scroll" }, el("table", {}, el("caption", {}, said("examples")), el("thead", {}, el("tr", {}, [main, other].map((y) => el("th", { scope: "col" }, y)))),
        el("tbody", {}, rows.map(([r, e]) => el("tr", {}, el("td", {}, path(name, r.source, e.original)), el("td", {}, path(name, r.versions, e.version))))))) : null,
      x.paired && x.without ? details(said("without.show", { language: other }), listed(x.lacking, name), x.without > x.lacking.length ? muted(said("more", { count: n(x.without - x.lacking.length) })) : null) : null,
      x.paired && x.alone ? details(said("alone.show", { language: other }), listed(x.extra, name), x.alone > x.extra.length ? muted(said("more", { count: n(x.alone - x.extra.length) })) : null) : null);
  }), found.more.length ? el("p", {}, state("warn", said("large"))) : null, found.unknown.length ? el("p", {}, state("warn", said("unknown", { names: found.unknown.map(name).join(app.language === "ar" ? "، " : ", ") }))) : null].filter(Boolean);
}
// What the usual names look like, for somebody whose documents were not found.
export const layouts = (app) => details(app.t("pairs.layouts"), el("ul", { class: "k-paths" }, [["en/page.docx", "ar/page.docx"], ["page.docx", "ar/page.docx"], ["page.en.docx", "page.ar.docx"], ["page.docx", "page.ar.docx"], ["English/page.docx", "عربي/page.docx"]].map((x) => el("li", {}, x.flatMap((y, i) => [i ? " · " : null, el("bdi", { dir: "ltr" }, y)])))), muted(app.t("pairs.layouts.folders")));
