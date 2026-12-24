"""Descriptions of web interfaces, OpenAPI 3 and Swagger 2: what they say, where they say it, and which operations no guide describes."""
from __future__ import annotations

import json
from pathlib import Path
import random
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.extract.api import COLUMNS, METHODS, TYPES, api_type, bases, call_pattern, operations, parse_api
from kazproof.extract.regions import Document
from kazproof.extract.statements import extract
from kazproof.extract.structured import Malformed, parse
from kazproof.extract.text import Text
from support.project import ProjectCase, source_toml

JSON, YAML = "application/json", "application/yaml"
SPEC = """openapi: 3.0.3
info:
  title: Records service
  version: "2.4"
  description: |
    Store and read records.

    ## Limits

    A client can send **100 requests** per minute.
    - Records are kept for 30 days.
servers:
  - url: https://api.example.invalid/v1
paths:
  /records:
    # Everybody can call this.
    get:
      summary: List the records
      description: "Returns at most 100 records.\\nUse \\"cursor\\" for the next page."
      parameters:
        - name: limit
          in: query
          description: Number of records in one answer.
            It defaults to 50.
          schema: {type: integer, default: 50, minimum: 1, maximum: 100}
        - $ref: "#/components/parameters/Cursor"
      responses:
        "200":
          description: The records.
          content:
            application/json:
              schema: {$ref: "shared.yaml#/Records"}
        "429":
          description: 'Too many requests. It''s possible to continue after 60 seconds.'
  /records/{id}:
    delete:
      operationId: deleteRecord
      responses:
        "204": {description: The record is deleted after 7 days.}
components:
  parameters:
    Cursor:
      name: cursor
      in: query
      schema: {type: string, maxLength: 200}
  schemas:
    Record:
      type: object
      description: One record.
      properties:
        name: {type: string, maxLength: 80, description: Must not be empty.}
        state:
          type: string
          enum: [draft, final]
"""


def load(text: str, media: str = YAML) -> Document:
    data = text.encode()
    return parse_api(Text(data), api_type(data, media))


def as_json(text: str, **options) -> str:
    return json.dumps(parse(text, YAML).plain(), **options)


def shown(document: Document) -> list[tuple]:
    return [(b.form, b.text, b.heading, {k: v for k, v in b.attrs.items() if k not in ("list", "item", "within")}) for b in document.blocks]


class ReadTests(unittest.TestCase):
    def test_statements_and_their_places(self):
        document, rows = load(SPEC), []
        for statement in extract(document, "en").statements:
            rows += [(document.text.line_of(x.start), " > ".join(x.context), x.text, document.text.text[x.start:x.end]) for x in statement.leaves]
        same = lambda line, chain, text: (line, chain, text, text)  # noqa: E731
        listing, removal = "/records > GET /records", "/records/{id} > DELETE /records/{id}"
        self.assertEqual(rows, [
            same(6, "", "Store and read records."),
            (10, "Limits", "A client can send 100 requests per minute.", "A client can send **100 requests** per minute."),
            same(11, "Limits", "Records are kept for 30 days."),
            same(18, listing, "List the records"),
            same(19, listing, "Returns at most 100 records."),
            (19, listing, 'Use "cursor" for the next page.', 'Use \\"cursor\\" for the next page.'),
            same(23, f"{listing} > limit > Description", "Number of records in one answer."),
            same(24, f"{listing} > limit > Description", "It defaults to 50."),
            same(25, f"{listing} > limit > Default", "50"), same(25, f"{listing} > limit > Minimum", "1"), same(25, f"{listing} > limit > Maximum", "100"),
            same(29, f"{listing} > 200 > Description", "The records."),
            same(34, f"{listing} > 429 > Description", "Too many requests."),
            (34, f"{listing} > 429 > Description", "It's possible to continue after 60 seconds.", "It''s possible to continue after 60 seconds."),
            same(39, f"{removal} > 204 > Description", "The record is deleted after 7 days."),
            same(45, "cursor > Maximum length", "200"),
            same(49, "Record", "One record."),
            same(51, "Record > name > Maximum length", "80"), same(51, "Record > name > Description", "Must not be empty."),
            same(54, "Record > state > Allowed values", "draft, final")])

    def test_nothing_is_left_out_silently(self):
        """Every value of the file is a part of a passage or listed under its key."""
        document = load(SPEC)
        listed = {b.attrs["key"] for b in document.blocks if b.form == "value"}
        passages = [(b.start, b.end) for b in document.blocks if b.form not in ("value", "heading")]
        for key, node in document.data.leaves():
            if node.kind == "scalar":
                self.assertNotEqual(key in listed, any(a < node.end and node.begin < b for a, b in passages), key)
        self.assertIn('paths./records/{id}.delete.operationId', listed)
        self.assertEqual(dict(document.left_out), {"reference to another file": 1})  # The one inside of the file is read where it leads.

    def test_json_says_the_same(self):
        for options in ({}, {"indent": 2}, {"indent": 1, "ensure_ascii": False}):
            text = as_json(SPEC, **options)
            document = load(text, JSON)
            self.assertEqual((document.form, shown(document)), ("api", shown(load(SPEC))))

    def test_the_older_format(self):
        document = load("""swagger: "2.0"
basePath: /v1/
paths:
  /files:
    post:
      description: Stores a file of at most 20 MB.
      parameters:
        - {name: days, in: query, type: integer, default: 30}
        - name: body
          in: body
          schema: {type: object, properties: {size: {type: integer, maximum: 20}}}
      responses: {"201": {description: Stored.}}
definitions:
  File:
    properties:
      parts: {type: array, items: {type: object, properties: {number: {type: integer, minimum: 1}}}}
""")
        cells = [(b.heading[-1], b.attrs["row_name"], b.attrs["column_name"], b.text) for b in document.blocks if b.form == "cell" and b.attrs["column"]]
        self.assertEqual(cells, [("POST /files", "days", "Default", "30"), ("POST /files", "size", "Maximum", "20"), ("POST /files", "201", "Description", "Stored."), ("File", "parts[].number", "Minimum", "1")])
        self.assertEqual(([n for n, _ in operations(document.data)], bases(document.data)), (["POST /files"], ("/v1",)))

    def test_arabic(self):
        document = load(as_json("openapi: 3.0.0\ninfo:\n  title: السجلات\n  description: تحفظ السجلات لمدة 30 يوما. ثم تحذف.\n"), JSON)  # Every letter is an escape here.
        found = [(x.text, document.text.text[x.start:x.end]) for s in extract(document, "ar").statements for x in s.leaves]
        self.assertEqual([t for t, _ in found], ["تحفظ السجلات لمدة 30 يوما.", "ثم تحذف."])
        self.assertEqual([json.loads(f'"{raw}"') for _, raw in found], [t for t, _ in found])

    def test_markdown_inside_an_operation(self):
        document = load("openapi: 3.0.0\npaths:\n  /a:\n    get:\n      parameters:\n        - name: limit\n          description: One\n            page.\n      description: |\n        ---\n        key: 5\n        ---\n\n        # Prices\n\n        | Plan | Rows |\n        | --- | --- |\n        | Basic | 100 |\n")
        blocks = {b.text.strip(): b for b in document.blocks}
        self.assertEqual((blocks["GET /a"].attrs["level"], blocks["Prices"].attrs["level"], blocks["100"].heading), (2, 3, ("/a", "GET /a", "Prices")))
        other = load("openapi: 3.0.0\ninfo:\n  description: |\n    | A |\n    | - |\n    | 1 |\n\n    | B |\n    | - |\n    | 2 |\npaths:\n  /a:\n    get:\n      parameters:\n        - name: limit\n      description: |\n        | C |\n        | - |\n        | 3 |\n")
        self.assertEqual(len({b.attrs["table"] for b in other.blocks if b.text.strip() in ("1", "2", "3", "limit")}), 4)
        self.assertIn("key: 5", blocks)  # Only a file can begin with settings.
        said = blocks["One page."]
        self.assertEqual(document.text.text[slice(*said.source(3, 4))], "\n            ")

    def test_problems_inside_a_text_are_told(self):
        document = load("openapi: 3.0.0\ninfo:\n  description: |\n    | a | b |\n    | - | - |\n    | 1 |\n")
        self.assertEqual([(p.status, document.text.line_of(p.start)) for p in document.problems], [("malformed", 6)])

    def test_a_broken_file_is_told(self):
        document = load("openapi: 3.0.0\ninfo:\n  title: x\n  title: y\n")
        self.assertEqual((document.blocks, [(p.status, document.text.line_of(p.start)) for p in document.problems]), ([], [("malformed", 4)]))

    def test_unusual_shapes(self):
        """What a tool would refuse is read as far as it goes and never stops the capture."""
        for text in ("openapi: 3.0.0\npaths: []\n", "openapi: 3.0.0\npaths: {/a: null}\n", "openapi: 3.0.0\npaths: {/a: {get: text}}\n", "openapi: 3.0.0\ninfo: 5\ntags: [a, 1]\nservers: x\n",
                     "openapi: 3.0.0\npaths:\n  /a:\n    get:\n      parameters: [x, {name: 5}, {name: a, schema: 1}]\n      responses: {200: x}\n", "openapi: 3.1.0\ncomponents: {schemas: {A: true}, parameters: [1]}\n"):
            with self.subTest(text):
                document = load(text)
                self.assertEqual((document.form, document.problems), ("api", []))
                self.assertEqual(len([b for b in document.blocks if b.form != "heading"]) > 0, True)


class RandomTests(unittest.TestCase):
    TEXTS = ("Kept for 30 days.", "Returns **50** records.\n\n- one\n- two `x`\n", 'Say "yes" or \'no\'.\n\n| a | b |\n|---|---|\n| 1 | 2 |\n', "تحفظ السجلات لمدة 30 يوما.", "## Head\nText after\nit.\n\n```\ncode: 1\n```\n",
             "a\\b C:\\x", "", " ", "\U0001f600 smile 5", "<b>5</b> &amp; more", "---\nkey: 5\n---\n", "[link](https://example.invalid) 7", "tab\there", "\ufeffmark")

    def schema(self, dice: random.Random, depth: int = 0) -> dict:
        found, kind = {"type": "object", "description": dice.choice(self.TEXTS)}, dice.randrange(6) if depth < 3 else 5
        if kind < 2:
            found["properties"] = {n: self.schema(dice, depth + 1) for n in dice.sample(["id", "a.b", "x-y", "200"], 2)}
        elif kind == 2:
            found["items"] = self.schema(dice, depth + 1)
        elif kind == 3:
            found[dice.choice(["allOf", "anyOf", "oneOf"])] = [self.schema(dice, depth + 1), {"$ref": "#/components/schemas/A"}]
        else:
            found |= {n: dice.choice([1, 2.5, True, None, "x", ["a", 1, None], {"q": 1}, []]) for n in dice.sample(list(COLUMNS), 3)}
        return found

    def operation(self, dice: random.Random) -> dict:
        say = lambda: dice.choice(self.TEXTS)  # noqa: E731
        return {"summary": say(), "description": say(), "parameters": [{"name": "limit", "in": "query", "description": say(), "schema": self.schema(dice, 2)}, {"$ref": "#/x"}, None],
                "requestBody": {"description": say(), "content": {"a/b": {"schema": self.schema(dice), "example": {"openapi": "3.1"}}}},
                "responses": {"200": {"description": say(), "headers": {"X-Rate": {"description": say()}}, "content": {"a/b": {"schema": self.schema(dice)}}}}}

    def test_places_in_any_notation(self):
        for seed in range(60):
            dice = random.Random(seed)
            whole = {"openapi": "3.1.0", "info": {"title": "T", "description": dice.choice(self.TEXTS)}, "paths": {f"/r{n}/{{id}}": {m: self.operation(dice) for m in dice.sample(METHODS, 2)} for n in range(2)},
                     "components": {"schemas": {"A": self.schema(dice)}, "responses": {"R": {"description": dice.choice(self.TEXTS)}}}}
            sides = []
            for options in ({}, {"indent": 2, "ensure_ascii": False}):
                document = load(json.dumps(whole, **options), JSON)
                sides.append(shown(document))
                source = document.text.text
                self.assertEqual(document.problems, [])
                for block in document.blocks:
                    for at in range(len(block.text)) if block.runs else ():
                        start, end = block.source(at, at + 1)
                        said, char = source[start:end], block.text[at]
                        self.assertTrue(said == char or char.isspace() or said[:1] in ("\\", "&") or not said and char == ",", (seed, block, char, said))
            self.assertEqual(*sides)


class RecognitionTests(unittest.TestCase):
    def test_what_is_a_description(self):
        for media, text, wanted in ((YAML, SPEC, True), (YAML, "'openapi': '3.1.0'\n", True), (YAML, "\ufeffswagger: '2.0'\n", True), (YAML, "# x\r\nopenapi: 3.0.0\r\n", True), (JSON, '{"a": 1, "swagger" : "2.0"}', True),
                                    (YAML, "tool:\n  openapi: 3.0.0\n", False), (YAML, "openapi: 2.0\n", False), (YAML, "openapi:3.0\n", False), (JSON, '{"example": {"openapi": "3.0.0"}}', False), (JSON, '{"openapi": "3.0.0"', False),
                                    ("text/markdown", "openapi: 3.0.0\n", False)):
            with self.subTest(text):
                self.assertEqual(api_type(text.encode(), media), TYPES[media] if wanted else media)

    def test_only_a_description_has_operations(self):
        with self.assertRaisesRegex(Malformed, "no OpenAPI 3 or Swagger 2 description"):
            list(operations(parse("paths: {/a: {get: {}}}\n", YAML)))

    def test_how_a_page_writes_a_call(self):
        pattern = call_pattern("GET /records/{id}", ("/v1",))
        for text in ("Call `GET /records/{id}`.", "GET /records/{record_id} returns", "GET https://api.example.invalid/v1/records/:id", "**GET** `/v1/records/<id>`".replace("*", ""), "GET /records/{id}/ is", "(GET /records/{id})"):
            with self.subTest(text):
                self.assertTrue(pattern.search(text))
        for text in ("GET /records", "GET /records/{id}/files", "DELETE /records/{id}", "WIDGET /records/{id}", "GET /v2/records/{id}", "GET /records/{id}.json", "get /records/{id}"):
            with self.subTest(text):
                self.assertFalse(pattern.search(text))
        self.assertFalse(call_pattern("GET /records").search("GET /records/{id}"))
        self.assertTrue(call_pattern("GET /records").search("GET /records?limit=5"))


class ProjectTests(ProjectCase):
    def setUp(self):
        super().setUp()
        self.write("api/openapi.yaml", SPEC)
        self.write("help/api.md", "# Records\n\n`GET /v1/records` returns at most 100 records.\n")
        self.configure(source_toml("help"), source_toml("api"), rules='[[registries]]\nid = "calls"\nsource = "api"\npath = "openapi.yaml"\nnames = "operations"\n')
        self.cli("init", self.config)

    def test_an_operation_that_no_guide_describes(self):
        self.assertEqual({x["name"]: (x["status"], x["line"]) for x in self.result("inventory", self.config)["names"]}, {"calls GET /records": ("documented", 17), "calls DELETE /records/{id}": ("documented", 36)})
        # The description itself is a page for readers. Taken for what the product does, it needs a guide beside it.
        self.configure(source_toml("help"), source_toml("api", role="behavior"), rules='[[registries]]\nid = "calls"\nsource = "api"\npath = "openapi.yaml"\nnames = "operations"\n')
        self.assertEqual({x["name"]: x["status"] for x in self.result("inventory", self.config, code=1)["names"]}, {"calls GET /records": "documented", "calls DELETE /records/{id}": "undocumented"})

    def test_a_change_is_told_by_its_key(self):
        for command in ("snapshot", "extract", "audit"):
            self.cli(command, self.config, code=None)
        self.write("api/openapi.yaml", SPEC.replace("default: 50", "default: 60").replace("# Everybody", "# Anybody"))
        changes = [(x["entity"], x["name"], x["before"], x["after"], x["line"]) for x in self.result("impact", self.config, code=None)["changes"]]
        self.assertEqual(changes, [("key", 'paths./records.get.parameters[name=limit].schema.default', "50", "60", 25)])


if __name__ == "__main__":
    unittest.main()
