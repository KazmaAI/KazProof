"""A small site generator for this example. It writes `site/` from `guide/`: python build.py [FOLDER]"""
import html
from pathlib import Path
import sys

PAGE = """<!doctype html>
<html lang="{language}" dir="{direction}">
<head>
<meta charset="utf-8">
<title>{title}</title>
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
        title, *rest = page.read_text(encoding="utf-8").strip().split("\n\n")
        title, language = html.escape(title.lstrip("# ")), page.parent.name
        body = "\n".join([f"<h1>{title}</h1>", *(f"<p>{html.escape(x)}</p>" for x in rest)])
        target = root / "site" / language / page.stem / "index.html"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(PAGE.format(language=language, direction="rtl" if language == "ar" else "ltr", title=title, body=body), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    build(Path(sys.argv[1] if len(sys.argv) > 1 else "."))
