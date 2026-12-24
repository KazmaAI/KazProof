// Before the rest of the page. An address from KazProof itself holds a word that works once, and the key of this start is given for it.
const given = new URLSearchParams(location.hash.slice(1)), once = given.get("once");
if (once) {
  let told = {};
  try { told = await (await fetch("/api/enter", { method: "POST", body: JSON.stringify({ once }) })).json(); }
  catch (problem) { console.warn(problem); } // The first question of the page says what is wrong.
  given.delete("once");
  if (told.ok) given.set("key", told.key);
  history.replaceState(null, "", told.ok ? `/#${given}` : `/#${given.get("page") || "/"}`);
}
// Says that the page closes, so that KazProof need not wait long. Another page that is still open speaks up by itself.
window.addEventListener("pagehide", () => {
  const key = sessionStorage.getItem("key");
  if (key) fetch("/api/bye", { method: "POST", keepalive: true, headers: { "X-KazProof-Key": key } }).catch(() => {});
});
