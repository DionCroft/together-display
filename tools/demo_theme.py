"""LondonBrief-style styling for the Tk simulator."""
from dataclasses import dataclass
import tkinter as tk
from tkinter import font, ttk


@dataclass(frozen=True)
class Palette:
    screen: str
    header: str
    card: str
    tile: str
    border: str
    text: str
    muted: str
    accent: str
    good: str
    warn: str
    bad: str
    button: str
    shadow: str


DARK = Palette("#111b16", "#2b1b13", "#3a2518", "#4a3020", "#c77d33",
               "#ffe7b0", "#d8b982", "#f2b84b", "#86efac", "#ffd166", "#fca5a5",
               "#63351f", "#050302")
PETAL = Palette("#f5eee9", "#f1dde4", "#fffaf3", "#f1e9f3", "#b89daf",
                 "#2b1d31", "#594860", "#55366c", "#315942", "#734619", "#8c354b",
                 "#e1d3ef", "#ddc8ce")
FOCUS = Palette("#eaf0e8", "#dde9de", "#f8fbf6", "#e3ede4", "#95ab9b",
                 "#182b24", "#3d554a", "#304e40", "#28523b", "#6a451c", "#833247",
                 "#c5dec9", "#cedbd0")
THEMES = {"Petal": PETAL, "Focus": FOCUS, "Dark": DARK}


class Theme:
    def __init__(self, root):
        self.root = root
        self.style = ttk.Style(root)
        self.style.theme_use("clam")
        mono = font.nametofont("TkFixedFont", root=root).actual("family")
        serif = "Georgia" if "Georgia" in font.families(root) else "TkDefaultFont"
        body = font.nametofont("TkDefaultFont", root=root).actual("family")
        self.fonts = {
            "title": (serif, -22, "bold"), "clock": (mono, -26, "bold"),
            "heading": (mono, -18, "bold"), "caption": (mono, -13, "bold"),
            "small": (mono, -12), "body": (body, -16), "button": (mono, -15, "bold"),
            "large": (mono, -32, "bold"),
        }
        self.palette = DARK
        self.apply(DARK)

    def apply(self, palette):
        self.palette = p = palette
        self.root.configure(background=p.screen)
        faces = {"Screen": p.screen, "Header": p.header, "Card": p.card, "Tile": p.tile,
                 "Edge": p.border, "Shadow": p.shadow}
        # Keep labels on the same face as their enclosing frame.
        inks = {"Text": p.text, "Muted": p.muted, "Accent": p.accent, "Good": p.good,
                "Warn": p.warn, "Bad": p.bad}
        for face, background in faces.items():
            self.style.configure(f"{face}.TFrame", background=background)
            for role, foreground in inks.items():
                self.style.configure(f"{face}.{role}.TLabel",
                                     background=background, foreground=foreground)
        for role, background, foreground, padding in (
            ("Solid", p.button, p.text, (10, 8)),
            ("Primary", p.accent, p.shadow if p is DARK else p.card, (12, 8)),
            ("Active", p.accent, p.shadow if p is DARK else p.card, (10, 9)),
            ("Tab", p.header, p.text, (10, 9)),
            ("Rail", p.header, p.text, (8, 6)),
        ):
            name = f"{role}.TButton"
            self.style.configure(name, background=background, foreground=foreground,
                                 bordercolor=p.border, lightcolor=background, darkcolor=background,
                                 focuscolor=foreground, borderwidth=2, relief="flat",
                                 padding=padding, font=self.fonts["small" if role == "Rail" else "button"])
            self.style.map(name,
                           background=[("disabled", p.tile), ("pressed", p.card), ("active", p.tile)],
                           foreground=[("disabled", p.muted), ("pressed", p.text), ("active", p.text)],
                           bordercolor=[("focus", p.text)])
        self.style.configure("Note.TEntry", fieldbackground=p.tile, foreground=p.text,
                             insertcolor=p.text, bordercolor=p.border, lightcolor=p.tile,
                             darkcolor=p.tile, padding=(8, 7))
        self.style.map("Note.TEntry", bordercolor=[("focus", p.text)])
        self.style.configure("Lamp.Horizontal.TScale", troughcolor=p.header,
                             background=p.accent, bordercolor=p.border,
                             lightcolor=p.accent, darkcolor=p.accent)
        self.style.layout("Pane.Vertical.TScrollbar", [
            ("Vertical.Scrollbar.trough", {"sticky": "nswe", "children": [
                ("Vertical.Scrollbar.thumb", {"expand": 1, "sticky": "nswe"}),
            ]}),
        ])
        self.style.configure("Pane.Vertical.TScrollbar", background=p.button, troughcolor=p.header,
                             bordercolor=p.card, lightcolor=p.button, darkcolor=p.button, gripcount=0)

    def frame(self, parent, face="Card", **kwargs):
        return ttk.Frame(parent, style=f"{face}.TFrame", **kwargs)

    def label(self, parent, text="", *, face="Card", role="Text", size="body", **kwargs):
        return ttk.Label(parent, text=text, style=f"{face}.{role}.TLabel",
                         font=self.fonts[size], **kwargs)

    def panel(self, parent, face="Card", inset=12):
        outer = self.frame(parent, "Shadow", padding=(0, 0, 3, 3))
        edge = self.frame(outer, "Edge", padding=2)
        edge.pack(fill="both", expand=True)
        inner = self.frame(edge, face, padding=inset)
        inner.pack(fill="both", expand=True)
        return outer, inner

    def button(self, parent, text, command, role="Solid"):
        return ttk.Button(parent, text=text, command=command, style=f"{role}.TButton",
                          width=0 if role == "Rail" else -9)


class ScrollPane:
    """Fit child cards to the viewport width and scroll only the active view."""
    def __init__(self, parent, theme, face):
        self.frame = theme.frame(parent, face)
        self.canvas = tk.Canvas(self.frame, width=1, height=1, highlightthickness=0,
                                borderwidth=0, yscrollincrement=18)
        gutter = theme.frame(self.frame, face, width=9)
        gutter.pack(side="right", fill="y", padx=(4, 0))
        self.scrollbar = ttk.Scrollbar(gutter, style="Pane.Vertical.TScrollbar",
                                       command=self.canvas.yview)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.canvas.configure(yscrollcommand=self._position)
        self.content = theme.frame(self.canvas, face)
        self.window = self.canvas.create_window(0, 0, anchor="nw", window=self.content)
        self.content.bind("<Configure>", self._bounds)
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self.window, width=e.width))
        self.canvas.bind("<Prior>", lambda _: self.canvas.yview_scroll(-1, "pages"))
        self.canvas.bind("<Next>", lambda _: self.canvas.yview_scroll(1, "pages"))
        self.face = face
        self.apply(theme)

    def apply(self, theme):
        self.canvas.configure(background=getattr(theme.palette, self.face.lower()))

    def _bounds(self, _event):
        self.canvas.configure(scrollregion=self.canvas.bbox(self.window))

    def _position(self, first, last):
        self.scrollbar.set(first, last)
        if float(last) - float(first) < 0.995:
            if not self.scrollbar.winfo_manager():
                self.scrollbar.place(relwidth=1, relheight=1)
        else:
            self.scrollbar.place_forget()

    def scroll(self, event):
        step = 1 if event.num == 5 or event.delta < 0 else -1
        self.canvas.yview_scroll(step * 2, "units")
        return "break"
