// KazProof as a program of this computer: how it came here, and what starts it. The server knows it, this page only shows it.
import { button, card, code, command, confirm, el, facts, head, icon, muted, primary, row, state, text, title } from "../parts.js";

const PARTS = [["start-menu", "menu", "list"], ["desktop", "desktop", "window"], ["command", "command", "terminal"]]; // word of the console, name of the texts, drawing

async function show(root, app) {
  const { t } = app, body = el("div");
  root.append(title(t("windows.here.title")), muted(t("windows.here.about")), body);
  const draw = (now) => body.replaceChildren(installation(now), ...(now.windows && now.installed !== "source" ? [head(t("windows.here.start")), el("div", { class: "cards starts" }, PARTS.map((x) => part(now, ...x)))] : [otherwise(now)]), ...away(now));
  const look = async () => draw((await app.ask("windows.show")).result);

  const installation = (now) => card(head(t("windows.here.how")), text(t(`windows.here.${now.installed}`)), facts([
    [t("windows.here.version"), now.version], [t("windows.here.python"), now.python], [t("windows.here.program"), code(now.folder)], [t("windows.here.settings"), code(now.settings)]]));

  const otherwise = (now) => (now.windows ? card(text(t("windows.source"))) : card(head(t("windows.here.start")), text(t("windows.onlywindows")), command("kazproof app --window")));

  function part(now, word, name, drawing) {
    const there = now.parts[word], another = word === "command" && now.another, other = word === "command" && !there && now.command;
    const act = there ? button(t(`windows.here.${name}.remove`), app.attempt(() => change("remove", word, name))) : (word === "start-menu" ? primary : button)(t(`windows.here.${name}.add`), app.attempt(() => change("add", word, name, now.places[word])));
    return el("section", { class: "card", data: { part: word } }, el("h3", {}, icon(drawing), " ", t(`windows.here.${name}`)),
      el("p", {}, state(another ? "warn" : there || other ? "ok" : "off", t(`windows.here.${name}.${another ? "another" : there ? "yes" : other ? "other" : "no"}`))), another || other ? el("p", {}, code(now.command)) : null, muted(t(`windows.here.${name}.about`)), row(act));
  }

  async function change(what, word, name, place) {
    if (what === "add" && !await confirm(t(`windows.here.${name}.ask`), [t(name === "command" ? "windows.here.looks" : "windows.here.adds"), el("p", {}, code(place))], t("windows.here.add"), t("windows.cancel"))) return;
    const told = await app.start(`windows.${what}`, { what: word, language: app.language }, { title: t(`windows.here.${name}.${what}`) });
    const { result } = told.outcome, done = result.there === (what === "add");
    draw(result);
    app.say(t(done ? (what === "add" ? "windows.here.added" : "windows.here.taken") : "windows.here.notfound"), done ? "ok" : "warn");
    body.querySelector(`[data-part="${word}"] button`)?.focus();
  }

  const away = (now) => (now.installed === "source" || !(now.windows || now.removal) ? [] : [card(head(t("windows.here.remove")), text(t(`windows.here.remove.${now.installed}`)), now.removal ? command(now.removal) : "")]);

  await look();
}

export const pages = [{ path: "/needs/program", title: "windows.here.title", icon: "window", show }];
