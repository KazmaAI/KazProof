"""The first stop of a browser if a person chose the port of the window.

Another program may have had this port before. What its pages left in the browser, such as a service worker, stands between the browser and
KazProof ever after, and it could read the word that opens the window. So the browser comes here first, to a port that nobody chose, lets
KazProof remove what is left at the other one, and only then goes on with the word. An own window of KazProof has a browser folder that no
other page has used, but it goes the same way.
"""
from __future__ import annotations

PAGE = b"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>KazProof</title>
<script type="module" src="/door.js"></script>
</head>
<body></body>
</html>
"""
SCRIPT = b"""const given = new URLSearchParams(location.hash.slice(1)), port = Number(given.get("at"));
given.delete("at");
if (Number.isInteger(port) && port > 0 && port < 65536) {
  const home = `${location.protocol}//${location.hostname}:${port}`;
  try { await fetch(`${home}/fresh`, { credentials: "include" }); } catch (problem) { console.warn(problem); } // The window opens all the same.
  location.replace(`${home}/#${given}`);
}
"""
FILES = {"/": ("text/html", PAGE), "/door.js": ("text/javascript", SCRIPT)}
