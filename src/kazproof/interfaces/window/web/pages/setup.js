export const pages = [
  { path: "/", title: "setup.start", async show(root, app) {
    const { title, muted, link, row } = app.parts;
    root.append(title(app.t("setup.start")), app.projects.length ? "" : muted(app.t("setup.none")), ...app.projects.map((x) => row(link(x.name, () => app.go(`/project/${x.id}`)), muted(x.path))));
  } },
];
