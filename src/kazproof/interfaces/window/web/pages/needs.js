// What KazProof needs: every part with its state, what it is for and what to do. The server knows the parts and the commands, this page only shows them.
import { busy, button, card, check, code, confirm, copy, details, el, facts, muted, quote, row, sentence, state, tag, text, title, to } from "../parts.js";

const NAMES = { python: "Python", git: "Git", tesseract: "Tesseract", docker: "Docker", bwrap: "bubblewrap" };
const TONES = { ready: "ok", needs_you: "warn", not_set_up: "off" };
const CALM = { done: "ok", already: "ok", restart: "warn", restart_first: "warn", refused: "off", stopped: "off" };
const ALIKE = ["docker", "bwrap"]; // they do the same work
const PAUSE = 700; // milliseconds between two looks at an installation

const named = (app, id) => NAMES[id] ?? app.t(`needs.${id}.name`);
const listed = (app, words) => new Intl.ListFormat(app.language, { type: "conjunction" }).format(words);
const outside = (address) => el("a", { href: address, target: "_blank", rel: "noopener noreferrer", dir: "ltr" }, address);
// It breaks between words only, so that no option looks like two.
const command = (value) => el("div", { class: "command needs-words" }, el("code", { dir: "ltr" }, value.split(" ").flatMap((word, n) => [n ? " " : "", el("span", {}, word)])), copy(value));

// What an installation did, in one sentence. What was found afterwards counts more than what the installer says.
function result(app, name, told) {
  const end = told.end === "done" && !told.found ? "unfound" : told.end === "already" && !told.found ? "hidden" : told.end;
  const nevertheless = told.found && !["done", "already", "restart"].includes(end) ? ` ${app.t("needs.end.nevertheless", { name })}` : "";
  return [CALM[end] ?? "error", app.t(`needs.end.${end}`, { name }) + nevertheless];
}

// Everything that a click would do, before it does it. The person accepts the terms, and nobody else.
function agreed(app, part, name) {
  const { t } = app, { publisher, home, license, terms } = part.install;
  const accept = check(t("needs.ask.accept", { name }), false, (on) => { yes.disabled = !on; });
  accept.classList.add("needs-accept");
  const asked = confirm(t("needs.ask.title", { name }), [
    text(t("needs.ask.what")), command(part.install.command),
    facts([[t("needs.ask.publisher"), [el("span", { dir: "auto" }, publisher), el("br"), outside(home)]], [t("needs.ask.internet"), t("needs.ask.internet.yes")], [t("needs.ask.permission"), t("needs.ask.permission.yes")],
      [t("needs.ask.more"), t(`needs.${part.id}.note`)], [t("needs.ask.terms"), [el("span", { dir: "auto" }, license), el("br"), outside(terms)]]]),
    accept,
  ], t("needs.ask.yes"), t("needs.ask.no"));
  const question = accept.closest("dialog"), yes = question.querySelector("button.primary");
  yes.disabled = true;
  accept.querySelector("input").focus({ preventScroll: true });
  question.scrollTop = 0;  // The command comes first, also in a low window.
  return asked;
}

async function show(root, app, rest) {
  const { t } = app;
  const sum = el("div", { role: "status", class: "needs-sum" }), list = el("div");
  const running = el("p"), said = quote("", { dir: "ltr" });
  let told, going = "";
  root.append(title(t("needs.title")), muted(t("needs.intro")), row(button(t("needs.again"), app.attempt(look))), sum, list);

  async function look() {
    if (!told) sum.replaceChildren(busy(t("needs.looking")));
    list.setAttribute("aria-busy", "true");
    try { told = await app.ask("needs.list"); }
    finally { list.removeAttribute("aria-busy"); }
    if (told.now.part && !going) {  // It was started before this page was opened.
      going = told.now.part;
      watch((now) => !now.part).then(() => { going = ""; if (root.isConnected) return look(); }).catch((problem) => app.say(sentence(problem.message), "error"));
    }
    draw();
  }

  // What the installation under way does, until `over` says that it has ended.
  async function watch(over) {
    for (let seen = false; ;) {
      const now = await app.ask("needs.now");
      if (!root.isConnected || over(now)) return;
      if (now.part) running.textContent = t(now.step === "check" ? "needs.checking" : "needs.running", { name: named(app, now.part) });
      else if (!seen) running.textContent = t("needs.waiting");
      seen ||= Boolean(now.part);
      said.textContent = now.said ?? "";
      said.hidden = !now.said;
      await new Promise((r) => setTimeout(r, PAUSE));
    }
  }

  async function install(part) {
    const name = named(app, part.id);
    if (!await agreed(app, part, name)) return;
    going = part.id;
    running.textContent = t("needs.waiting");
    said.hidden = true;
    draw();
    let over = false;
    const work = app.start("needs.install", { part: part.id, terms: true }, { title: t("needs.installing", { name }) });
    watch(() => over).catch(() => {});  // The work itself tells what went wrong.
    try { await work; }
    catch (problem) { if (!["failed", "stopped"].includes(problem.kind)) throw problem; }  // How it ended stands in the next look.
    finally { over = true; going = ""; }
    if (root.isConnected) { await look(); document.getElementById(`needs-${part.id}`)?.focus(); return; }
    const last = (await app.ask("needs.list")).ended[part.id];
    if (last) { const [tone, sentence] = result(app, name, last); app.say(sentence, tone); }
  }

  function draw() {
    const names = (ids) => listed(app, ids.map((x) => named(app, x)));
    const open = told.parts.filter((x) => x.state === "needs_you").map((x) => x.id);
    sum.replaceChildren(el("p", {}, state("ok", t("needs.works")), " ", t(told.missing.length ? "needs.some" : open.length ? "needs.there" : "needs.all", { names: names(told.missing) })), open.length ? el("p", {}, state("warn", t("needs.open", { names: names(open) }))) : "");
    list.replaceChildren(...told.parts.map(drawn));
  }

  function drawn(part) {
    const name = named(app, part.id), there = part.state !== "not_set_up";
    const twin = ALIKE.includes(part.id) && !there && !told.missing.includes(part.id) ? ALIKE.find((x) => x !== part.id) : "";
    const box = card(
      el("div", { class: "head" }, el("h2", { id: `needs-${part.id}`, tabindex: "-1" }, name), state(TONES[part.state], t(`needs.state.${part.state}`)), part.optional ? tag(t("needs.optional")) : ""),
      text(t(`needs.${part.id}.for`)),
      there && part.place ? el("p", { class: "muted" }, part.version ? `${t("needs.version", { version: part.version })} ` : "", code(part.place)) : "",
      there && part.languages?.length ? muted(t("needs.languages", { languages: listed(app, part.languages.map((x) => t(`needs.language.${x}`))) })) : "",
      there ? "" : muted(twin ? t("needs.twin", { name: named(app, twin) }) : t(`needs.${part.id}.without`)),
    );
    box.classList.add("need");
    box.dataset.part = part.id;
    if (going === part.id) box.append(el("div", { class: "going" }, running, said));
    else box.append(...[ended(part, name), ...todo(part, name, there)].filter(Boolean));
    return box;
  }

  function ended(part, name) {
    const last = told.ended[part.id];
    if (!last) return "";
    const [tone, sentence] = result(app, name, last), words = [last.said, last.code].filter(Boolean).join(" · ");
    return el("div", { class: "ended", role: "status" }, el("p", {}, state(tone, sentence)), words && tone !== "ok" ? details(t("needs.said"), quote(words)) : "");
  }

  function todo(part, name, there) {
    const parts = [];
    if (part.why) parts.push(el("p", { class: "todo" }, state("warn", t(`needs.why.${part.why}`))));
    if (part.why === "stopped" && told.system === "linux") parts.push(text(t("needs.docker.right")));
    if (part.install) parts.push(row(button(t("needs.install"), () => install(part).catch((problem) => app.say(sentence(problem.message), "error")), { disabled: Boolean(going), "aria-label": t("needs.install.name", { name }) }), el("span", { class: "muted" }, t("needs.install.first"))));
    else if (part.copy) parts.push(text(t("needs.copy.what")), command(part.copy));
    else if (part.files?.length && told.system === "windows") parts.push(way(part));
    else if (!there) parts.push(text(part.id === "font" ? t("needs.font.byhand") : told.system === "windows" ? t("needs.nowinget", { name }) : t("needs.byhand")));
    if (part.page && (!part.install || told.ended[part.id])) parts.push(el("p", {}, t("needs.page"), " ", outside(part.page)));
    if (part.line && part.state === "ready") parts.push(details(t("needs.line", { name }), text(t(`needs.${part.id}.line`)), command(part.line), app.project ? to(t("needs.settings"), `/project/${app.project}/settings`) : ""));
    return parts;
  }

  // Language data has no package of its own, so the page explains the way instead of promising one.
  const way = (part) => el("div", {}, text(t("needs.data.why")), el("ol", { class: "way" },
    el("li", {}, t("needs.data.get"), " ", listed(app, part.files), el("br"), outside(part.data)),
    el("li", {}, t("needs.data.put"), part.folder ? command(part.folder) : ""),
    el("li", {}, t("needs.data.again"))));

  await look();
  if (rest && told.parts.some((x) => x.id === rest)) setTimeout(() => document.getElementById(`needs-${rest}`)?.focus()); // Another page sent the person to this part. The frame first puts the page in its place.
}

export const pages = [{ path: "/needs", title: "needs.title", icon: "needs", show }];
