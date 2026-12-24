// Runs before the first picture, so that nobody sees the wrong look or language for a moment. The texts are on their way while the rest loads.
(() => {
  const given = new URLSearchParams(location.hash.slice(1)), root = document.documentElement;
  const chosen = (name, allowed) => { const value = given.get(name) || sessionStorage.getItem(name) || ""; return allowed.includes(value) ? value : ""; };
  root.dataset.look = chosen("look", ["system", "dark", "light"]) || "system";
  const language = chosen("language", ["en", "ar"]) || (navigator.language.startsWith("ar") ? "ar" : "en");
  root.lang = language;
  root.dir = language === "ar" ? "rtl" : "ltr";
  const fetched = (name) => fetch(`/texts/${name}.json`).then((x) => x.json());
  globalThis.early = Object.fromEntries([...new Set(["en", language])].map((x) => [x, fetched(x)]));
  for (const wait of Object.values(globalThis.early)) wait.catch(() => {});
})();
