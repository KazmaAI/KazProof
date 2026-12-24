export const pages = [
  { path: "/", title: "start.projects", async show(root, app) {
    const { title, muted, link, row } = app.parts;
    root.append(title(app.t("start.projects")), app.projects.length ? "" : muted(app.t("start.none")), ...app.projects.map((x) => row(link(x.name, () => app.go(`/project/${x.id}`)), muted(x.path))));
  } },
];
