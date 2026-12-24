"""A small file format without lines, so that tests of the later steps do not depend on one real format.

Every line of the file is one part: page | left top right bottom | confidence or nothing | form | text
"""
from __future__ import annotations

from unittest.mock import patch

from kazproof.extract import documents
from kazproof.extract.structured import Malformed
from kazproof.extract.transcript import Cell, Piece, Place, Scribe, Transcript

PDF = "application/pdf"


def page(*rows: tuple) -> bytes:
    return "\n".join(" | ".join(map(str, row)) for row in rows).encode()


def reader(version: str = "1", say=str):
    """`say` changes the words, as another version of a reader could."""
    def read(data: bytes) -> Transcript:
        scribe, table = Scribe("test-pages", version, unit="page"), []

        def close():
            if table:
                scribe.table(table)
                table.clear()

        try:
            rows = [[x.strip() for x in line.split("|", 4)] for line in data.decode().splitlines()]
            last = 0
            for number, box, confidence, form, said in rows:
                last = int(number)
                place = Place(page=last, box=tuple(map(int, box.split())), confidence=int(confidence) if confidence else None)
                if form != "row":
                    close()
                if form == "row":
                    table.append([Cell((Piece(say(x.strip()), place),)) for x in said.split(";")])
                elif form.startswith("h"):
                    scribe.heading(int(form[1:]), [Piece(say(said), place)])
                elif form == "p":
                    scribe.add("paragraph", [Piece(say(said), place)])
                elif form == "missing":
                    scribe.problem("unsupported", said, place)
                elif form == "left":
                    scribe.leave(said)
                else:
                    raise ValueError(form)
            close()
            return scribe.done(last)
        except ValueError:
            raise Malformed("the pages are damaged", 0) from None
    return read


def transcribed(version: str = "1", say=str):
    """Let PDF files be read in the small format."""
    return patch.dict(documents.TRANSCRIBERS, {PDF: documents.Transcriber("test-pages", version, reader(version, say))}, clear=True)
