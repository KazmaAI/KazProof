// Every building block of the window once, with invented content. Only tests load this file: `WindowCase.sample(page)`.
const LEFT = "A book is returned within 21 days. Only librarians can delete an account.", RIGHT = "A book is returned within 30 days. Only librarians delete an account.";
const AR_LEFT = "يُعاد الكتاب خلال 21 يومًا.", AR_RIGHT = "يُعاد الكتاب خلال 30 يومًا إلى المكتبة.";
export const seen = [];

export const pages = [
  { path: "/sample", title: "app.details", hidden: true, async show(root, app) {
    const p = app.parts, t = app.t, { el } = p, told = (x) => () => seen.push(x);
    root.append(
      p.title("Every building block"), p.text("Invented content, only for tests."), p.muted("Something less important"),
      p.row(p.primary("Primary", told("primary")), p.button("Button", told("button")), p.link("Link button", told("link")), p.to("Link to the help", "/help"), p.primary("Primary, not now", null, { disabled: true }), p.button("Button, not now", null, { disabled: true })),
      p.row(...["critical", "high", "medium", "low", "good", "decide", "info"].map((x) => p.tag(x, x))),
      p.row(...["ok", "warn", "error", "off", "busy"].map((x) => p.state(x, `State ${x}`))),
      p.card(p.head("A card"), p.text("With text"), p.muted("and muted text"), ...["ok", "warn", "error", "off"].map((x) => p.state(x, x)), p.link("Link in a card", null), p.code("policy/lending.md"), p.quote(AR_LEFT)),
      p.head("Fields"),
      p.field("One line", p.input("Text", { id: "line" }), "What belongs here"), p.field("Several lines", p.area("", { placeholder: "Nothing yet" })), p.field("A choice", p.select([["a", "First"], ["b", "Second"]], "b")),
      p.check("A box", true, told("tick"), "with an explanation"), p.choose("One of these", [["x", "Folder", "Everything below it"], ["y", "Files", "Only the ones you choose"]], "y", (x) => seen.push(x)),
      p.head("Facts"), p.facts([["Documents", app.number(1234567)], ["Size", app.size(1530000)], ["Took", app.lasting(3725)], ["Checked", app.time("2026-12-24T14:05:09Z")], ["Before", app.time(Date.now() - 7200000, "ago")], ["Day", app.time("2026-12-24T14:05:09Z", "day")]]),
      p.details("More about it", () => p.text("Only asked for when it is opened")),
      p.command("kazproof app"), p.busy("Still reading"),
      p.head("Two passages"), p.passages({ title: "Rules", text: LEFT, place: "policy/lending.md:5" }, { title: "Help", text: RIGHT, place: "help/en/loans.md:5", note: "Written for members" }), p.passages({ title: "القواعد", text: AR_LEFT, lang: "ar" }, { title: "Page", text: AR_RIGHT, lang: "ar" }), p.passages({ title: "Rules", text: "" }, { title: "Help", text: "Only here" }),
      p.quote(p.marked(p.differ(LEFT, RIGHT)), { id: "both" }),
      p.head("Lists"),
      p.filters([{ name: "text", label: "Search", search: true }, { name: "kind", label: "Kind", choices: [["a", "First kind"], ["b", "Second kind"]] }, { name: "open", label: "Only open ones", tick: true }], (x) => { seen.push(x); list.again(0); }),
    );
    let gone = false;
    const list = p.paged({ size: 10, label: "Things", load: async (from, size) => ({ rows: gone ? [] : Array.from({ length: Math.min(size, 23 - from) }, (_, n) => from + n + 1), total: gone ? 0 : 23 }), draw: (x) => p.row(p.link(`Thing ${x}`, told(x)), p.muted("somewhere")), none: () => p.empty("Nothing waits here", "Nobody has checked these documents yet.", p.primary("Check now", told("check"))) });
    root.append(list, p.row(p.button("Take all away", () => { gone = true; list.again(); })),
      p.paged({ rows: [["a", 1], ["b", 2]], heads: ["Name", "Number"], draw: (x) => [x[0], app.number(x[1])] }),
      p.empty("Nothing waits", "The last check found nothing that a person has to decide. It did not read 2 files.", p.button("Show these files", told("files"))),
      p.head("Questions"),
      p.row(p.button("Ask", async () => seen.push(await p.confirm("Accept this?", "It then counts for 30 days.", "Accept", t("app.cancel"), { more: p.quote(LEFT) }))),
        p.button("Ask about danger", async () => seen.push(await p.confirm("Delete the backup?", [p.state("warn", "This cannot be undone"), "The file is deleted."], "Delete", t("app.cancel"), { danger: true }))),
        p.button("Ask for a reason", async () => seen.push(await p.prompt("Dismiss this?", "Say why.", [{ name: "reason", label: "Reason", needed: true, area: true, hint: "It stays in the history." }, { name: "until", label: "Until" }], "Dismiss", t("app.cancel")))),
        p.button("Say good", () => app.say("It is saved")), p.button("Say bad", () => app.say("It could not be saved", "error"))),
      p.foot(p.primary("Go on", told("on")), p.button(t("app.back"), told("back"))));
    await list.ready;
  } },
  { path: "/sample/steps", title: "app.steps", hidden: true, async show(root, app) {
    const p = app.parts;
    await p.steps(root, [
      { title: "Documents", show(body, data) { body.append(p.text("Which folder holds your documents?"), p.field("Folder", p.input(data.folder ?? "", { id: "folder", on: { input: (e) => { data.folder = e.target.value; } } }))); }, check: (data) => (data.folder ? "" : "Choose a folder first.") },
      { title: "What decides", async show(body) { await new Promise((r) => setTimeout(r, 30)); body.append(p.text("Later")); }, async check(data) { if (data.folder === "bad") throw new Error("This folder cannot be read"); } },
      { title: "Name", show(body) { body.append(p.text("The last one")); }, primary: "Create the project" },
    ], { data: {}, done: (data) => seen.push({ done: data.folder }), cancel: () => seen.push("cancelled") }).ready;
  } },
  { path: "/sample/slow", title: "app.nothing", hidden: true, async show(root, app) { await new Promise((r) => setTimeout(r, 700)); root.append(app.parts.title("Slow")); } },
  { path: "/sample/bad", title: "app.nothing", hidden: true, async show() { throw new Error("The file is not there any more"); } },
];
