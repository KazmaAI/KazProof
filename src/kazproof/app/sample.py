"""An invented library, so that everything can be tried before there are documents of one's own. It is the sample of docs/FIRST-STEPS.md."""
from __future__ import annotations

PROJECT = """schema = 1
project = {name}
languages = ["en", "ar"]
as_of = {moment}

# What the library decided
[[sources]]
id = "policy"
kind = "files"
root = "policy"
role = "obligation"
approval = "approved"
owner = "board"

# What the program does
[[sources]]
id = "product"
kind = "files"
root = "product"
role = "behavior"
owner = "builders"

# What readers are told, in two languages
[[sources]]
id = "help"
kind = "files"
root = "help"
role = "publication"
owner = "writers"

[sources.locales]
en = ["en/**"]
ar = ["ar/**"]

[[rules]]
id = "lending"
question = "obligation"
within = "all"
authority = ["policy"]
targets = ["help"]
require_approval = true

[[translations]]
id = "help"
source = "help"
pages = [{{ from = "{{lang}}/{{page}}.md", to = "{{lang}}/{{page}}.md" }}]
"""
FILES = {
    "help/ar/account.md": """# حسابك

يمكن لجميع الأعضاء حذف حساب العضو.
""",
    "help/ar/loans.md": """# استعارة كتاب

يمكنك استعارة 5 كتب كحد أقصى في المرة الواحدة.

أعد الكتاب خلال 30 يومًا.

يُرسل تذكير قبل 3 أيام من النهاية.
""",
    "help/en/account.md": """# Your account

Only librarians can delete a member account.
""",
    "help/en/loans.md": """# Borrow a book

You can borrow at most 5 books at a time.

Return a book within 30 days.

A reminder is sent 3 days before the end.
""",
    "policy/lending.md": """# Lending rules

A member can borrow at most 5 books at a time.

A book is returned within 21 days.

Only librarians can delete a member account.
""",
    "product/settings.toml": """# Sample library, release 1
[loans]
days = 21
books = 5

[reminders]
days = 3
""",
}
