"""The connector of docs/CONNECTORS.md for an invented wiki. The wiki is a file that holds everything that ever happened in it.

It needs nothing of KazProof: one JSON object comes in, and one goes out. A real one asks the interface of its system instead of a file.
"""
import json
import sys


def described(event, *more):
    """A document as it became with this event. Only one that may be read has a path and a text."""
    keys = ("id", "version", "state") if event["state"] != "present" else ("id", "version", "state", "path", "text")
    return {k: event[k] for k in (*keys, *more)}


def answer(request, wiki):
    ask, cursor, limit = request["ask"], request.get("cursor"), request.get("limit", 500)
    page = {"position": wiki["position"]}
    log = sorted(wiki["log"], key=lambda event: event["position"])
    now = {event["id"]: event for event in log}  # The newest event of each page counts.
    if ask == "content":
        page["items"] = [described(now[x]) for x in request["ids"] if x in now]
    elif ask == "full":
        # The cursor holds the position at which the list began, and the last page that was handed over.
        began, _, after = (cursor or f"{wiki['position']}:").partition(":")
        rest = [now[x] for x in sorted(now) if x > after and now[x]["state"] == "present"]
        page.update(items=[described(x) for x in rest[:limit]], stable=True)
        page.update({"next": f"{began}:{rest[limit - 1]['id']}"} if len(rest) > limit else {"resume": f"since-{began}"})
    else:
        word, _, since = cursor.partition("-")
        if word != "since" or not since.isdecimal() or int(since) > wiki["position"]:
            return {"error": "expired"}
        rest = [x for x in log if x["position"] > int(since)]
        page["items"] = [described(x, "position") for x in rest[:limit]]  # Only changes tell when they happened.
        if len(rest) > limit:
            page.update(position=rest[limit - 1]["position"], next=f"since-{rest[limit - 1]['position']}")
        else:
            page["resume"] = f"since-{wiki['position']}"
    return page


request = json.load(sys.stdin)
with open(sys.argv[1], encoding="utf-8") as file:
    wiki = json.load(file)
asked = {k: request[k] for k in ("scope", "ask", "cursor") if k in request}
if request["scope"] != "help":
    page = {"error": "denied"}  # This wiki has one area only.
else:
    page = answer(request, wiki)
json.dump({"format": "kazproof.connector-page", "schema": 1, **asked, **page}, sys.stdout)
