"""A small site generator for this example. It writes `site/` from `guide/`: python build.py [FOLDER]"""
import html
from pathlib import Path
import sys

NOT_FOR_READERS = {"For the support team", "لفريق الدعم", "Pour l’équipe d’assistance"}
PAGE = """<!doctype html>
<html lang="{language}" dir="{direction}">
<head>
<meta charset="utf-8">
<title>{title}</title>
<link rel="stylesheet" href="/site.css">
</head>
<body>
<main>
{body}
</main>
</body>
</html>
"""


def build(root: Path) -> None:
    for page in sorted((root / "guide").glob("*/*.md")):
        body, title, hidden = [], "", False
        for block in page.read_text(encoding="utf-8").strip().split("\n\n"):
            if block.startswith("#"):
                level, text = len(block) - len(block.lstrip("#")), block.lstrip("# ")
                title, hidden = title or text, text in NOT_FOR_READERS
                written = f"<h{level}>{html.escape(text)}</h{level}>"
            elif block.startswith(":::"):
                written = f'<div class="warning"><p>{html.escape(block.splitlines()[1])}</p></div>'
            else:
                written = f"<p>{html.escape(block)}</p>"
            if not hidden:
                body.append(written)
        language = page.parent.name
        target = root / "site" / language / page.stem / "index.html"
        target.parent.mkdir(parents=True, exist_ok=True)
        text = PAGE.format(language=language, direction="rtl" if language == "ar" else "ltr", title=html.escape(title), body="\n".join(body))
        target.write_text(text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    build(Path(sys.argv[1] if len(sys.argv) > 1 else "."))
