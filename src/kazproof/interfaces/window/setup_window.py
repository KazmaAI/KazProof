"""The window of the setup: the plan, a click, the steps, the result. The same colors and habits as the window of KazT3.

It only holds widgets. What is made and removed is decided in `setup.py`. Tk comes with the Python of python.org.
"""
from __future__ import annotations

from collections.abc import Callable
import hashlib
import json
import os
from pathlib import Path
import queue
import struct
import sys
import threading
import time
import zipfile
from typing import Any

from . import program, setup
from .computer import Computer, here

try:
    import tkinter as tk
    from tkinter import font, messagebox, ttk
except ImportError:  # Some systems bring Python without it. Only Windows needs this window, and `__main__` of the setup file has looked.
    pass

THEMES = {
    "dark": {"INK": "#EEF3FB", "MUTED": "#9FB0C9", "ACCENT": "#2563EB", "ACCENT_DARK": "#1D4ED8", "BRAND": "#8AB8FF", "PAGE": "#0E1626", "SHELL": "#121B2E", "LINE": "#1E2D4A", "SOFT": "#1B2945",
             "FIELD": "#0A1120", "EDGE": "#2B3D63", "FAINT": "#5D6F8A", "OFF": "#243456", "OK": "#34D399", "ERROR": "#F87171"},
    "light": {"INK": "#0C1526", "MUTED": "#55687E", "ACCENT": "#2563EB", "ACCENT_DARK": "#1D4ED8", "BRAND": "#1D4ED8", "PAGE": "#FFFFFF", "SHELL": "#F6F7F9", "LINE": "#D6DCE7", "SOFT": "#DBEAFE",
              "FIELD": "#FFFFFF", "EDGE": "#CBD5E1", "FAINT": "#98A2B3", "OFF": "#A9BBDD", "OK": "#157347", "ERROR": "#B42318"},
}
PERSONAL = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
LANGUAGES = (("en", "English"), ("ar", "العربية"))
WIDTH = 720
PIECE = 196  # bytes. Tk draws a longer line in pieces of 200, and Windows then puts the letters of each piece in order alone, so the end of an Arabic line would stand at its beginning
STEPS = ("folder", "env", "package", "try", "keep", "menu", "desktop", "command", "entry")


def picture(icon: bytes, size: int) -> bytes:
    """The PNG of this size out of the icon file."""
    for n in range(struct.unpack_from("<H", icon, 4)[0]):
        width, *_, length, offset = struct.unpack_from("<BBBBHHII", icon, 6 + 16 * n)
        if width == size:
            return icon[offset:offset + length]
    raise ValueError(f"no picture of {size}")


def look(computer: Computer) -> str:
    """What the person chose for the window, or what Windows uses for programs."""
    try:
        chosen = json.loads((computer.settings / "window.json").read_text(encoding="utf-8"))["look"]
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        chosen = ""
    if chosen in THEMES:
        return chosen
    light = computer.registry.read(PERSONAL, "AppsUseLightTheme")
    return "light" if light and light[0] else "dark"


class Window:
    def __init__(self, root: tk.Tk, computer: Computer, package: setup.Package | None, *, removing: bool = False, repairing: bool = False, threaded: bool = True):
        self.root, self.computer, self.package, self.threaded = root, computer, package, threaded
        self.language, self.colors = program.language(computer.settings), THEMES[look(computer)]
        self.scale = max(root.winfo_fpixels("1i") / 96.0, 1.0)
        self.repairing = repairing  # The Start menu could not start KazProof and opened this window instead.
        self.busy, self.said, self.marks = False, queue.SimpleQueue(), {}
        self.wish = setup.known(package, computer)["wish"]
        self.settings = tk.BooleanVar(root, value=False)
        self.desktop, self.command = tk.BooleanVar(root, value=self.wish.desktop), tk.BooleanVar(root, value=self.wish.command)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<Escape>", lambda e: self.close())
        root.report_callback_exception = self.crash
        self.page: Callable[[], None] = self.ask_removal if removing else self.ask
        self.draw()

    # What the widgets look like --------------------------------------------------------------

    def style(self) -> None:
        c, root = self.colors, self.root
        known = font.families(root)
        family = next((n for n in ("IBM Plex Sans", "Segoe UI") if n in known), "TkDefaultFont")
        font.nametofont("TkDefaultFont", root).configure(family=family, size=10)
        self.fonts = {"text": font.nametofont("TkDefaultFont", root), "title": font.Font(root, family=family, size=16, weight="bold"), "head": font.Font(root, family=family, size=10, weight="bold"),
                      "mono": font.Font(root, family="Consolas" if "Consolas" in known else "Courier", size=9)}
        root.configure(background=c["PAGE"])
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure(".", background=c["PAGE"], foreground=c["INK"], font=self.fonts["text"], bordercolor=c["LINE"], lightcolor=c["PAGE"], darkcolor=c["PAGE"], troughcolor=c["SHELL"], focuscolor=c["BRAND"])
        for name, background, ink, line in (("TButton", c["SHELL"], c["INK"], c["EDGE"]), ("Primary.TButton", c["ACCENT"], "#FFFFFF", c["ACCENT"])):
            style.configure(name, padding=(14, 6), background=background, foreground=ink, bordercolor=line, lightcolor=background, darkcolor=background, font=self.fonts["head" if "." in name else "text"])
        style.map("TButton", background=[("active", c["SOFT"])], foreground=[("disabled", c["FAINT"])])
        style.map("Primary.TButton", background=[("disabled", c["OFF"]), ("active", c["ACCENT_DARK"])], foreground=[("disabled", "#FFFFFF")], bordercolor=[("focus", c["BRAND"]), ("disabled", c["OFF"])])
        style.configure("Link.TButton", padding=(4, 2), background=c["SHELL"], foreground=c["BRAND"], borderwidth=0, relief="flat", font=self.fonts["head"], lightcolor=c["SHELL"], darkcolor=c["SHELL"], bordercolor=c["SHELL"])
        style.map("Link.TButton", background=[("active", c["SHELL"])], foreground=[("active", c["INK"])])
        style.configure("TScrollbar", background=c["SOFT"], arrowcolor=c["MUTED"], bordercolor=c["SHELL"], lightcolor=c["SOFT"], darkcolor=c["SOFT"])
        style.map("TScrollbar", background=[("active", c["EDGE"])])
        if os.name == "nt":  # The bar with the title follows.
            try:
                import ctypes
                root.update_idletasks()
                dark = ctypes.c_int(c is THEMES["dark"])
                ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.windll.user32.GetParent(root.winfo_id()), 20, ctypes.byref(dark), ctypes.sizeof(dark))
            except (OSError, AttributeError):
                pass

    def t(self, name: str, **values: object) -> str:
        return setup.say(self.language, name, **values)

    @property
    def start(self) -> str:
        return "right" if self.language == "ar" else "left"

    @property
    def end(self) -> str:
        return "left" if self.language == "ar" else "right"

    def turned(self, text: str) -> str:
        """Each line in Arabic has to say that it runs from right to left, or a word in Latin letters would stand in the wrong place."""
        return f"\u202b{text}\u202c" if self.language == "ar" else text

    def lines(self, text: str, kind: str, width: int) -> str:
        """Broken here and not by Tk, so that every line can say its direction. A sign from another font does not belong into a text, because Tk draws it as a piece of its own."""
        if self.language != "ar" or kind == "mono":
            return text
        done, line, measure = [], "", self.fonts[kind].measure
        for word in text.split():
            longer = f"{line} {word}"
            if line and (measure(longer) > width or len(self.turned(longer).encode("utf-8")) > PIECE):
                done.append(line)
                line = word
            else:
                line = f"{line} {word}".strip()
        return "\n".join(map(self.turned, (*done, line)))

    def label(self, parent: tk.Misc, text: str, kind: str = "text", ink: str = "INK", shell: bool = False, room: int = 0, **pack: Any) -> tk.Label:
        width = int(WIDTH * self.scale) - 56 - room
        made = tk.Label(parent, text=self.lines(text, kind, width), font=self.fonts[kind], foreground=self.colors[ink], background=self.colors["SHELL" if shell else "PAGE"],
                        justify=self.start, anchor="e" if self.language == "ar" else "w", wraplength=width)
        made.pack(**{"fill": "x", **pack})
        return made

    def draw(self, low: bool = False) -> None:
        """The whole window again, after a change of language or for another page. On a `low` screen the page can be moved, so that nothing of it is cut off."""
        self.boxes: dict[str, tk.Checkbutton] = {}
        for child in self.root.winfo_children():
            child.destroy()
        self.style()
        self.root.title(self.turned(self.t("windows.setup")))
        head = tk.Frame(self.root, background=self.colors["SHELL"])
        head.pack(fill="x")
        icon = self.package.icon if self.package else b""
        if icon:
            self.mark = tk.PhotoImage(master=self.root, data=picture(icon, 48 if self.scale >= 1.4 else 32))
            self.large = tk.PhotoImage(master=self.root, data=picture(icon, 64))
            self.root.iconphoto(True, self.large, self.mark)
            tk.Label(head, image=self.mark, background=self.colors["SHELL"]).pack(side=self.start, padx=(20, 0) if self.start == "left" else (0, 20), pady=10)
        self.label(head, "KazProof", "title", "BRAND", shell=True, side=self.start, padx=10, fill="none")
        if self.package:
            self.label(head, self.t("windows.version", version=self.package.version), ink="MUTED", shell=True, side=self.start, fill="none")
        other = next(x for x in LANGUAGES if x[0] != self.language)
        ttk.Button(head, text=other[1], style="Link.TButton", command=lambda: self.speak(other[0])).pack(side=self.end, padx=18)
        self.rule(side="top")
        self.foot = tk.Frame(self.root, background=self.colors["PAGE"])
        self.foot.pack(side="bottom", fill="x", padx=28, pady=(6, 20))
        self.rule(side="bottom", padx=28, pady=(14, 8))
        self.body = tk.Frame(self.root, background=self.colors["PAGE"])
        self.body.pack(fill="both", expand=True, padx=28, pady=(20, 0))
        beside = self.moved() if low else 0
        self.page()
        self.root.update_idletasks()
        most = self.most()
        if not low and self.root.winfo_reqheight() > most:
            return self.draw(low=True)
        width = int(WIDTH * self.scale) + beside
        height = most if low else max(self.root.winfo_reqheight(), int(430 * self.scale))
        self.root.geometry(f"{width}x{height}")
        self.root.resizable(False, False)

    def most(self) -> int:
        """The height that a window can have beside the bars of Windows."""
        return self.root.winfo_screenheight() - int(80 * self.scale)

    def moved(self) -> int:
        """Put the page into a part that can be moved with the wheel, the keys and a bar, and return the width of the bar."""
        canvas = tk.Canvas(self.body, background=self.colors["PAGE"], highlightthickness=0, width=1, height=1)
        bar = ttk.Scrollbar(self.body, command=canvas.yview)
        bar.pack(side=self.end, fill="y")
        canvas.pack(side=self.start, fill="both", expand=True)
        self.body = tk.Frame(canvas, background=self.colors["PAGE"])
        page = canvas.create_window(0, 0, window=self.body, anchor="nw")
        canvas.configure(yscrollcommand=bar.set)
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(page, width=e.width))
        self.body.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        for key, much, what in (("<Up>", -1, "units"), ("<Down>", 1, "units"), ("<Prior>", -1, "pages"), ("<Next>", 1, "pages")):
            self.root.bind(key, lambda e, much=much, what=what: canvas.winfo_exists() and canvas.yview_scroll(much, what))
        self.root.bind("<MouseWheel>", lambda e: canvas.winfo_exists() and canvas.yview_scroll(-1 if e.delta > 0 else 1, "units"))
        return bar.winfo_reqwidth()

    def rule(self, **pack: Any) -> None:
        tk.Frame(self.root, height=1, background=self.colors["LINE"]).pack(fill="x", **pack)

    def speak(self, language: str) -> None:
        if not self.busy:
            self.language = language
            self.draw()

    def go(self, page: Callable[[], None]) -> None:
        self.page = page
        self.draw()

    def button(self, name: str, act: Callable[[], None], *, primary: bool = False, at_start: bool = False) -> ttk.Button:
        made = ttk.Button(self.foot, text=self.turned(self.t(name)), command=act, style="Primary.TButton" if primary else "TButton")
        made.pack(side=self.start if at_start else self.end, padx=(8, 0) if self.end == "right" and not at_start else (0, 8))
        if primary:
            made.focus_set()
            made.bind("<Return>", lambda e: made.invoke())
        return made

    def heading(self, title: str, about: str = "") -> None:
        self.label(self.body, title, "title")
        if about:
            self.label(self.body, about, ink="MUTED", pady=(4, 6))

    def items(self, name: str, rows: list[setup.Line], sign: str, ink: str) -> None:
        """A list with a sign before each line, and paths below in their own direction."""
        if not rows:
            return
        self.label(self.body, self.t(name), "head", pady=(12, 2))
        for text, path in rows:
            line = tk.Frame(self.body, background=self.colors["PAGE"])
            line.pack(fill="x", pady=1)
            self.label(line, sign, "head", ink, side=self.start, fill="none", anchor="n", padx=(0, 8) if self.start == "left" else (8, 0))
            words = tk.Frame(line, background=self.colors["PAGE"])
            words.pack(side=self.start, fill="x", expand=True)
            self.label(words, self.t(text, python=f"Python {sys.version.split()[0]}"), room=30)
            if path:
                self.label(words, path, "mono", "MUTED", room=30)

    def check(self, name: str, variable: tk.BooleanVar) -> None:
        line = tk.Frame(self.body, background=self.colors["PAGE"])
        line.pack(fill="x", pady=(2, 0))
        c = self.colors
        # The one of ttk shows a cross, and a cross can also mean no.
        box = self.boxes[name] = tk.Checkbutton(line, variable=variable, command=lambda: self.ticked(name), background=c["PAGE"], activebackground=c["PAGE"], foreground=c["BRAND"], activeforeground=c["BRAND"], selectcolor=c["FIELD"],
                                                highlightthickness=1, highlightbackground=c["PAGE"], highlightcolor=c["BRAND"], borderwidth=0, padx=0, pady=0)
        box.pack(side=self.start)
        self.label(line, self.t(name), side=self.start, fill="none", room=40).bind("<Button-1>", lambda e: box.invoke())

    def ticked(self, name: str) -> None:
        """The plan follows. The keyboard stays at the box, or the next press of the space bar would begin the installation."""
        self.draw()
        self.boxes[name].focus_set()

    # The pages of the setup ------------------------------------------------------------------

    def ask(self) -> None:
        known = setup.known(self.package, self.computer)
        try:
            setup.check(self.computer)
        except setup.Refused as problem:
            return self.refused(problem, "windows.failed.title", self.ask if problem.name not in ("windows.account", "windows.percent") else None)  # The same try cannot help there.
        self.wish = setup.Wish(self.desktop.get(), self.command.get())
        if known["there"]:
            same = known["version"] == known["new"]
            finished = setup.listing(self.computer).done
            if self.repairing:
                self.heading(self.t("windows.repair.title"), self.t("windows.repair.about"))
            else:
                self.heading(self.t("windows.again.title", version=known["version"]).replace("  ", " "), self.t("windows.again.unknown" if not finished else "windows.again.same" if same else "windows.again.newer", new=known["new"]))
            go = "windows.go.repair" if same or not finished else "windows.go.update"
        else:
            self.heading(self.t("windows.install.title"), self.t("windows.install.about"))
            go = "windows.go.install"
        self.check("windows.wish.desktop", self.desktop)
        self.check("windows.wish.command", self.command)
        plan = setup.plan(self.computer, self.wish)
        self.items("windows.renews" if known["there"] else "windows.makes", plan["makes"], "+", "OK")
        self.items("windows.drops", plan["drops"], "−", "ERROR")
        self.items("windows.stays", plan["stays"], "•", "MUTED")
        self.button(go, self.install, primary=True)
        self.button("windows.cancel", self.close)
        if known["there"]:
            self.button("windows.go.remove", lambda: self.go(self.ask_removal), at_start=True)

    def progress(self, title: str, about: str, names: tuple[str, ...]) -> None:
        self.heading(self.t(title), self.t(about) if about else "")
        self.marks = {}
        for name in names:
            line = tk.Frame(self.body, background=self.colors["PAGE"])
            line.pack(fill="x", pady=2)
            sign = self.label(line, "○", "head", "FAINT", side=self.start, fill="none", padx=(0, 8) if self.start == "left" else (8, 0))
            self.marks[name] = sign, self.label(line, self.t(f"windows.step.{name}"), ink="MUTED", side=self.start, room=40)

    def step(self, name: str) -> None:
        """The steps before this one are done."""
        for one, (sign, words) in self.marks.items():
            if one == name:
                sign.configure(text="…", foreground=self.colors["BRAND"])
                words.configure(foreground=self.colors["INK"])
                return
            sign.configure(text="✓", foreground=self.colors["OK"])

    def install(self) -> None:
        self.wish = setup.Wish(self.desktop.get(), self.command.get())
        steps = tuple(s for s in STEPS if s not in ("desktop", "command") or getattr(self.wish, s))
        self.go(lambda: self.progress("windows.working", "windows.working.about", steps))
        self.work(lambda tell: setup.install(self.computer, self.package, self.wish, tell), lambda _: self.go(self.installed), "windows.failed.title", self.ask)

    def installed(self) -> None:
        self.heading(self.t("windows.done.title"), self.t("windows.done.about", version=self.package.version))
        if self.wish.command:
            found = setup.answers(self.computer)
            if found == setup.Layout(self.computer).command:
                self.label(self.body, self.t("windows.done.command"), pady=(6, 0))
            else:
                self.label(self.body, self.t("windows.done.other"), pady=(6, 0))
                self.label(self.body, str(found or ""), "mono", "MUTED")
        self.label(self.body, self.t("windows.done.remove"), pady=(6, 0))
        self.button("windows.go.open", self.open, primary=True)
        self.button("windows.close", self.close)

    def open(self) -> None:
        self.computer.start([setup.Layout(self.computer).windowed, *program.STARTED])
        self.close()

    def ask_removal(self) -> None:
        try:
            plan = setup.removal(self.computer, self.settings.get())
        except setup.Refused as problem:
            return self.refused(problem, "windows.remove.title", None)
        self.heading(self.t("windows.remove.title"), self.t("windows.remove.about"))
        self.check("windows.wish.settings", self.settings)
        self.items("windows.goes", plan["goes"], "−", "ERROR")
        self.items("windows.remains", plan["stays"], "•", "MUTED")
        self.button("windows.cancel", self.close, primary=True)  # As in KazT3, the key that everybody presses deletes nothing.
        self.button("windows.go.delete", self.remove)

    def remove(self) -> None:
        settings = self.settings.get()
        self.go(lambda: self.progress("windows.removing", "", ("env", "menu", *(["settings"] if settings else []), "entry")))
        self.work(lambda tell: setup.remove(self.computer, settings, tell), lambda left: self.go(lambda: self.removed(left)), "windows.notremoved.title", self.ask_removal)

    def removed(self, left: list[str]) -> None:
        self.heading(self.t("windows.notremoved.title" if left else "windows.removed.title"), self.t("windows.removed.about"))
        again = bool(left) and setup.listing(self.computer) is not None
        if left:
            self.label(self.body, self.t("windows.left.used" if again else "windows.left"), ink="ERROR", pady=(6, 0))
            self.label(self.body, "\n".join(left[:12]), "mono")
        if again:
            self.button("windows.go.again", lambda: self.go(self.ask_removal), primary=True)
        self.button("windows.close", self.close, primary=not again)

    def refused(self, problem: setup.Refused, title: str, again: Callable[[], None] | None) -> None:
        self.heading(self.t(title))
        line = tk.Frame(self.body, background=self.colors["PAGE"])
        line.pack(fill="x", pady=(8, 2))
        self.label(line, "✕", "head", "ERROR", side=self.start, fill="none", anchor="n", padx=(0, 8) if self.start == "left" else (8, 0))
        self.label(line, problem.told(self.language), ink="ERROR", side=self.start, room=30)
        if problem.detail:
            self.label(self.body, problem.detail, "mono")
        left = getattr(problem, "left", [])
        self.label(self.body, self.t("windows.left.again" if left else "windows.undone" if isinstance(problem, setup.Failed) else "windows.untouched"), pady=(10, 0))
        if left:
            self.label(self.body, "\n".join(left[:12]), "mono")
        if again:
            self.button("windows.go.again", lambda: self.go(again), primary=True)
        self.button("windows.close", self.close)

    # Work beside the window ------------------------------------------------------------------

    def work(self, act: Callable[[setup.Tell], Any], done: Callable[[Any], None], title: str, again: Callable[[], None]) -> None:
        def run() -> None:
            try:
                self.said.put(("done", act(lambda name: self.said.put(("step", name)))))
            except setup.Refused as problem:
                self.said.put(("refused", problem))
            except BaseException as problem:  # noqa: BLE001 - shown in the window
                self.said.put(("refused", setup.Refused("windows.failed.title", f"{type(problem).__name__}: {problem}")))

        def listen() -> None:
            while not self.said.empty():
                kind, what = self.said.get()
                if kind == "step":
                    self.step(what)
                    continue
                self.busy = False
                return done(what) if kind == "done" else self.go(lambda: self.refused(what, title, again))
            self.root.after(80, listen)
        self.busy = True
        if self.threaded:
            threading.Thread(target=run, daemon=True).start()
        else:
            run()
        listen()

    def close(self) -> None:
        """Not in the middle of a step. It would leave half of it behind."""
        if not self.busy:
            self.root.destroy()

    def crash(self, kind: type, value: BaseException, trace: Any) -> None:
        messagebox.showerror("KazProof", f"{kind.__name__}: {value}", parent=self.root)


def sharp() -> None:
    """Windows would otherwise enlarge the window like a picture on a screen with small dots."""
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (OSError, AttributeError):
            pass


def alone(programs: Path) -> bool:
    """One window of the setup at a time, or two would take each other's files away. Many people click twice, so a second one brings the first one forward and ends. Windows lets go of the name when the program ends in any way."""
    if os.name != "nt":
        return True
    import ctypes
    kernel, until = ctypes.WinDLL("kernel32", use_last_error=True), time.monotonic() + program.COMING
    kernel.CreateMutexW.restype = ctypes.c_void_p
    name = "Local\\KazProof-Setup-" + hashlib.sha256(os.path.normcase(programs).encode("utf-8", "surrogatepass")).hexdigest()[:16]
    names = {setup.say(language, "windows.setup") for language, _ in LANGUAGES}
    while True:
        handle = kernel.CreateMutexW(None, False, name)
        if handle and ctypes.get_last_error() != 183:
            return True
        if handle:
            kernel.CloseHandle(ctypes.c_void_p(handle))
        if program.to_front(lambda owner, title, kind: kind == "TkTopLevel" and owner != os.getpid() and title.strip("\u202b\u202c") in names) or time.monotonic() > until:
            return False
        time.sleep(0.2)


def main(file: Path, argv: list[str] | None = None, *, computer: Computer | None = None) -> int:
    """What the setup file starts, with its own path."""
    given = sys.argv[1:] if argv is None else argv
    sharp()
    root = tk.Tk()
    root.withdraw()
    try:
        os.chdir(Path.home())  # Windows deletes no folder that a program works in.
        for language, _ in LANGUAGES:
            setup.texts(language)  # The removal deletes the file that holds them.
        found = computer or here()
        if not alone(found.programs):
            return 0
        try:
            package = setup.Package.read(file)
        except zipfile.BadZipFile:
            messagebox.showerror("KazProof", setup.say(program.language(found.settings), "windows.damaged"), parent=root)
            return 1
        Window(root, found, package, removing="--remove" in given, repairing="--repair" in given)
    except Exception as problem:
        messagebox.showerror("KazProof", f"{type(problem).__name__}: {problem}", parent=root)
        return 1
    root.deiconify()
    root.mainloop()
    return 0
