"""An invented model for docs/ASSISTANCE.md. It knows two answers by heart and understands nothing.

It shows how a program of your own answers KazProof: one JSON object comes in, and one goes out.
"""
import json
import sys

ANSWERS = {
    "The export keeps the order of the rows.": ("contradicted", "return sorted(items, reverse=True)", "The rows are sorted, newest first."),
    "Reports are encrypted before they are stored.": ("supported", "return put(encrypt(report, key))", "The report is encrypted and then stored."),
}

question = json.load(sys.stdin)
material = json.loads(question["material"])
known = ANSWERS.get(material.get("statement", {}).get("text", ""))
answer = {"reason": "This is not in my table.", "verdict": "insufficient", "citations": []}
if known:
    verdict, words, reason = known
    passage = next((x["id"] for x in material["evidence"] if words in x["text"]), None)
    if passage:
        answer = {"reason": reason, "verdict": verdict, "citations": [{"passage": passage, "quote": words}]}
json.dump({"schema": 1, "status": "answered", "model": question["model"], "text": json.dumps(answer), "usage": {"input_tokens": 900, "output_tokens": 60}}, sys.stdout)
