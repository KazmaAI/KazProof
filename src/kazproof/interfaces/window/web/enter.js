// Before the rest of the page. An address from KazProof itself holds a word that works once, and the key of this start is given for it.
export let spent = false; // whether the word of this address does not count: it was used, or it is too old
const given = new URLSearchParams(location.hash.slice(1)), once = given.get("once");
if (once) {
  let told = {};
  try { told = await (await fetch("/api/enter", { method: "POST", body: JSON.stringify({ once }) })).json(); }
  catch (problem) { console.warn(problem); } // The first question of the page says what is wrong.
  // The key never stands in the address, because the browser keeps every address in its history.
  spent = told.ok === false;
  if (told.ok) for (const [name, value] of [["key", told.key], ["look", given.get("look")], ["language", given.get("language")]]) if (value) sessionStorage.setItem(name, value);
  history.replaceState(null, "", `/#${given.get("page") || "/"}`);
}
// Says that the page closes, so that KazProof need not wait long. Another page that is still open speaks up by itself.
window.addEventListener("pagehide", () => {
  const key = sessionStorage.getItem("key");
  if (key) fetch("/api/bye", { method: "POST", keepalive: true, headers: { "X-KazProof-Key": key } }).catch(() => {});
});
