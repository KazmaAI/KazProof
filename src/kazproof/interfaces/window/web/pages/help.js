// The ideas behind KazProof in plain words, the keyboard, what leaves the computer, and where the settings lie.
export const pages = [
  { path: "/help", title: "help.title", icon: "help", async show(root, app) {
    const { title, head, text, card, facts, table, command, row, button, code, el, icon } = app.parts, t = app.t;
    const about = await app.ask("core.about");
    root.append(
      title(t("help.title")), text(t("help.intro")),
      head(t("help.order")), el("ol", {}, [1, 2, 3, 4, 5].map((n) => el("li", {}, t(`help.order.${n}`)))),
      head(t("help.ideas")),
      el("div", { class: "cards" }, ["statement", "governing", "finding", "incomplete", "approved"].map((x) => card(el("h3", {}, t(`help.${x}`)), text(t(`help.${x}.about`))))),
      head(t("help.private")), text(t("help.private.about")), text(t("help.private.may")),
      head(t("help.keys")),
      table([t("help.key"), t("help.does")], [["Tab", "tab"], ["Enter", "enter"], ["Space", "space"], ["↑ ↓", "arrows"], ["Esc", "escape"]].map(([key, name]) => [el("kbd", { dir: "ltr" }, key), t(`help.key.${name}`)])),
      el("p", { class: "muted" }, t("help.key.first")),
      head(t("help.program")),
      facts([[t("help.version"), el("span", { dir: "ltr" }, about.version)], [t("help.python"), el("span", { dir: "ltr" }, about.python)], [t("help.system"), el("span", { dir: "ltr" }, about.system)]]),
      head(t("help.place")), text(t("help.place.about")), command(about.settings),
      head(t("help.quit")), text(t("help.quit.alone")), text(t("help.quit.about")), el("p", { class: "muted" }, t("help.quit.keys")), row(button([icon("quit"), t("app.quit")], app.attempt(() => app.quit()))),
    );
  } },
];
