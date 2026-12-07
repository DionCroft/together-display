"""Two touch-sized windows acting as the two simulated MQTT displays."""
import json
import os
import sys
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import ttk
from zoneinfo import ZoneInfo

from services.together.briefing import tfl_group, visible_source
from services.together.display import Display
from services.together.mqtt import Settings
from tools.connect_codes import paint
from tools.demo_theme import DARK, LIGHT, ScrollPane, Theme

WEATHER_PIXELS = {
    "sun": (".a...a.", "...a...", "..aaa..", "aaaaaaa", "..aaa..", "...a...", ".a...a."),
    "cloud": ("..aa...", ".aaaa..", "aassss.", ".ssssss", "sssssss", ".mmmmm.", "......."),
    "rain": ("...ss..", "..ssss.", ".ssssss", "sssssss", ".......", ".m.m.m.", "..m.m.."),
    "empty": (".......", ".......", ".......", ".mmmmm.", ".......", ".......", "......."),
}


class Window:
    def __init__(self, root, directory, display, name, phone_url="", wifi_payload=""):
        self.root, self.display, self.directory = root, display, directory
        self.phone_url, self.wifi_payload = phone_url, wifi_payload
        device = display.settings.devices[display.identity]
        self.tz = ZoneInfo(device.get("timezone", "Europe/London"))
        self.names = {cfg["person"]: cfg.get("name", cfg["person"])
                      for cfg in display.settings.devices.values()}
        self.theme = Theme(root)
        self.notes_key = self.brief_key = None
        self.last_notice = None
        self.selected = None
        self.rows = {}
        self.current = "Board"
        self.notice_text = tk.StringVar(root)
        root.title(f"Together Display | {name}")
        root.geometry("480x480+" + ("55" if display.identity == "display-a" else "550") + "+70")
        root.minsize(440, 480)
        self.build_header(name)
        self.build_footer()
        self.build_pages()
        root.bind("<MouseWheel>", self.wheel)
        root.bind("<Button-4>", self.wheel)
        root.bind("<Button-5>", self.wheel)
        root.protocol("WM_DELETE_WINDOW", root.destroy)
        display.start()
        self.refresh()

    def build_header(self, name):
        t = self.theme
        shell, header = t.panel(self.root, "Header", inset=10)
        shell.pack(fill="x", padx=14, pady=(13, 8))
        nameplate = t.frame(header, "Header")
        nameplate.pack(side="left", fill="x", expand=True)
        t.label(nameplate, "TOGETHER DISPLAY", face="Header", size="title").pack(anchor="w")
        self.status = t.label(nameplate, face="Header", role="Muted", size="small")
        self.status.pack(anchor="w", pady=(3, 0))
        self.device_label = f"{name.upper()}  /  SIMULATED"
        timeplate = t.frame(header, "Header")
        timeplate.pack(side="right")
        self.clock = t.label(timeplate, face="Header", size="clock")
        self.clock.pack(anchor="e")
        self.date = t.label(timeplate, face="Header", role="Accent", size="small")
        self.date.pack(anchor="e")

    def build_footer(self):
        t = self.theme
        controls = t.frame(self.root, "Screen")
        controls.pack(side="bottom", fill="x", padx=14, pady=(8, 12))
        self.offline = t.button(controls, "Disconnect", self.toggle, "Rail")
        self.offline.pack(side="left", padx=(0, 5))
        self.retry_button = t.button(controls, "Retry last request", self.retry, "Rail")
        self.retry_button.pack(side="left", padx=(0, 5))
        if self.display.identity == "display-a":
            t.button(controls, "Restart bridge", lambda: (self.directory / "restart").touch(),
                     "Rail").pack(side="left")
        self.theme_button = t.button(controls, "Light", self.toggle_theme, "Rail")
        self.theme_button.pack(side="right")

    def build_pages(self):
        t = self.theme
        tabs = t.frame(self.root, "Screen")
        tabs.pack(fill="x", padx=14, pady=(0, 8))
        self.pages, self.tabs, self.panes = {}, {}, {}
        for name in ("Board", "Briefing", "Room", "Connect"):
            self.tabs[name] = t.button(tabs, name, lambda page=name: self.show(page), "Tab")
            self.tabs[name].pack(side="left", fill="x", expand=True, padx=(0 if name == "Board" else 5, 0))
            self.pages[name] = t.frame(self.root, "Screen")
        self.build_board(self.pages["Board"])
        self.build_briefing(self.pages["Briefing"])
        self.build_room(self.pages["Room"])
        self.build_connect(self.pages["Connect"])
        self.show("Board")

    def show(self, page):
        self.pages[self.current].pack_forget()
        self.tabs[self.current].configure(style="Tab.TButton")
        self.current = page
        self.pages[page].pack(fill="both", expand=True, padx=14)
        self.tabs[page].configure(style="Active.TButton")

    def wheel(self, event):
        pane = self.panes.get(self.current)
        if pane is not None:
            return pane.scroll(event)
        return None

    def build_board(self, page):
        t = self.theme
        shell, board = t.panel(page, inset=9)
        shell.pack(fill="both", expand=True)
        title = t.frame(board)
        title.pack(fill="x")
        t.label(title, "PINNED NOTES", role="Accent", size="caption").pack(side="left")
        self.count = t.label(title, role="Muted", size="small")
        self.count.pack(side="right")
        compose = t.frame(board)
        compose.pack(fill="x", pady=(7, 5))
        self.entry = ttk.Entry(compose, font=t.fonts["body"], style="Note.TEntry", width=16)
        self.entry.pack(side="left", fill="x", expand=True)
        self.entry.bind("<Return>", lambda _: self.create())
        t.button(compose, "Pin", self.create, "Primary").pack(side="right", padx=(6, 0))
        actions = t.frame(board)
        actions.pack(fill="x", pady=(0, 6))
        t.button(actions, "Home by seven", lambda: self.create("Home by seven"), "Rail").pack(side="left")
        self.archive_button = t.button(actions, "Archive", lambda: self.on_note("note.archive"), "Rail")
        self.archive_button.pack(side="right")
        self.seen_button = t.button(actions, "Seen", lambda: self.on_note("note.seen"), "Rail")
        self.seen_button.pack(side="right", padx=5)
        self.notice = t.label(board, textvariable=self.notice_text, role="Muted", size="small",
                              wraplength=380, justify="left")
        self.notice.pack(side="bottom", fill="x", pady=(5, 0))
        self.panes["Board"] = ScrollPane(board, t, "Card")
        self.panes["Board"].frame.pack(fill="both", expand=True)

    def build_briefing(self, page):
        t = self.theme
        pane = self.panes["Briefing"] = ScrollPane(page, t, "Screen")
        pane.frame.pack(fill="both", expand=True)
        self.feed_notice = t.label(pane.content, face="Screen", role="Text", size="caption")
        self.weather_shell, self.weather = t.panel(pane.content, inset=(10, 7))
        self.weather_shell.pack(fill="x", pady=(0, 6))
        self.travel_shell, self.travel = t.panel(pane.content, inset=(10, 7))
        self.travel_shell.pack(fill="x")

    def build_room(self, page):
        t = self.theme
        pane = self.panes["Room"] = ScrollPane(page, t, "Screen")
        pane.frame.pack(fill="both", expand=True)
        shell, lights = t.panel(pane.content, inset=13)
        shell.pack(fill="x", pady=(0, 8))
        t.label(lights, "ROOM LIGHT", role="Accent", size="caption").pack(anchor="w")
        row = t.frame(lights)
        row.pack(fill="x", pady=(4, 7))
        self.lamp_status = t.label(row, "Simulated lamp · Off", size="heading")
        self.lamp_status.pack(side="left")
        self.lamp_on = False
        self.power = t.button(row, "Turn on", self.toggle_lamp, "Primary")
        self.power.pack(side="right")
        self.level = t.label(lights, "Brightness  70%", role="Muted", size="caption")
        self.level.pack(anchor="w", pady=(3, 3))
        self.slider = ttk.Scale(lights, from_=1, to=100, value=70, style="Lamp.Horizontal.TScale",
                               command=lambda value: self.level.configure(text=f"Brightness  {round(float(value))}%"))
        self.slider.pack(fill="x", pady=(1, 4))
        shell, environment = t.panel(pane.content, inset=13)
        shell.pack(fill="x")
        t.label(environment, "ENVIRONMENT", role="Accent", size="caption").pack(anchor="w")
        t.label(environment, "Sensor not connected", size="heading").pack(anchor="w", pady=(5, 0))

    def build_connect(self, page):
        t = self.theme
        shell, panel = t.panel(page, inset=10)
        shell.pack(fill="both", expand=True)
        choices = t.frame(panel)
        choices.pack(fill="x")
        for text, payload, hint in (
            ("Send a note", self.phone_url, "Scan on the same network to pin a note."),
            ("Join Wi-Fi", self.wifi_payload, "Scan with your phone camera to join the room Wi-Fi."),
        ):
            button = t.button(choices, text, lambda data=payload, caption=hint: self.show_code(data, caption))
            button.pack(side="left", fill="x", expand=True, padx=2)
            if not payload:
                button.state(["disabled"])
        self.connect_hint = t.label(panel, size="small", role="Muted", justify="center", wraplength=365)
        self.connect_hint.pack(pady=(8, 5))
        self.qr = tk.Canvas(panel, width=192, height=192, bg="white", borderwidth=0, highlightthickness=0)
        if self.phone_url:
            self.show_code(self.phone_url, "Scan on the same network to pin a note.")
        elif self.wifi_payload:
            self.connect_hint.configure(text="Choose Join Wi-Fi to reveal the network code.")
        else:
            self.connect_hint.configure(text="Start with --phone-access for note links or --wifi-qr for Wi-Fi.")

    def show_code(self, payload, hint):
        paint(self.qr, payload)
        self.connect_hint.configure(text=hint)
        self.qr.pack()

    def toggle_lamp(self):
        self.lamp_on = not self.lamp_on
        self.lamp_status.configure(text=f"Simulated lamp · {'On' if self.lamp_on else 'Off'}")
        self.power.configure(text="Turn off" if self.lamp_on else "Turn on")

    def toggle_theme(self):
        self.theme.apply(LIGHT if self.theme.palette is DARK else DARK)
        self.theme_button.configure(text="Light" if self.theme.palette is DARK else "Dark")
        for pane in self.panes.values():
            pane.apply(self.theme)
        self.brief_key = None
        self.apply_selection()

    def submit(self, operation, **data):
        try:
            self.display.submit(operation, **data)
        except (ValueError, OSError) as exc:
            self.notice_text.set(str(exc))
            return False
        return True

    def create(self, text=None):
        if self.submit("note.create", body=text if text is not None else self.entry.get()):
            self.entry.delete(0, tk.END)

    def select(self, note_id):
        self.selected = note_id
        self.apply_selection()

    def apply_selection(self):
        for note_id, (frame, _) in self.rows.items():
            frame.configure(style="Edge.TFrame" if note_id == self.selected else "Tile.TFrame")
        note = self.rows.get(self.selected)
        data = note[1] if note else {}
        self.seen_button.state(["!disabled"] if note and not data["seen_at"].get(self.display.person)
                               else ["disabled"])
        own = note and data["author_id"] == self.display.person
        self.archive_button.state(["!disabled"] if own else ["disabled"])

    def on_note(self, operation):
        selected = self.rows.get(self.selected)
        if selected:
            _, note = selected
            data = {"note_id": note["note_id"]}
            if operation == "note.archive":
                data["expected_revision"] = note["revision"]
            self.submit(operation, **data)

    def retry(self):
        if self.display.last_sent:
            try:
                self.display.queue(self.display.last_sent)
            except (ValueError, OSError) as exc:
                self.notice_text.set(str(exc))

    def toggle(self):
        if self.display.client:
            self.display.stop()
            self.offline.configure(text="Reconnect")
        else:
            self.display.start()
            self.offline.configure(text="Disconnect")

    def local_time(self, timestamp, fmt="%d %b %H:%M"):
        return datetime.fromisoformat(timestamp).astimezone(self.tz).strftime(fmt)

    def render_notes(self, board, outbox):
        t = self.theme
        pane = self.panes["Board"]
        position = pane.canvas.yview()[0]
        for widget in pane.content.winfo_children():
            widget.destroy()
        notes = (board or {}).get("notes", [])
        self.rows.clear()
        self.count.configure(text=f"{len(notes)} pinned")
        for note in notes:
            note_id = note["note_id"]
            border = t.frame(pane.content, "Tile", padding=2, takefocus=True)
            border.pack(fill="x", pady=(0, 5))
            card = t.frame(border, "Tile", padding=(7, 5))
            card.pack(fill="x")
            author = self.names.get(note["author_id"], note["author_id"])
            time = self.local_time(note["created_at"])
            author_label = t.label(card, f"{author.upper()}  ·  {time}", face="Tile", role="Accent", size="small")
            body = t.label(card, note["body"], face="Tile", justify="left", wraplength=350)
            card.bind("<Configure>", lambda e, label=body: label.configure(wraplength=max(80, e.width - 14)))
            seen = [self.names.get(person, person).removeprefix("Display ")
                    for person, at in note["seen_at"].items() if at]
            seen_label = t.label(card, "Seen by " + ", ".join(seen) if seen else "Awaiting Seen",
                                 face="Tile", role="Good" if seen else "Muted", size="small")
            for widget in (author_label, body, seen_label):
                widget.pack(anchor="w", fill="x")
            for widget in (border, card, author_label, body, seen_label):
                widget.bind("<Button-1>", lambda _, key=note_id: self.select(key))
            border.bind("<FocusIn>", lambda _, key=note_id: self.select(key))
            self.rows[note_id] = (border, note)
        if not notes and not outbox:
            t.label(pane.content, "No pinned notes", role="Muted").pack(anchor="w", pady=13)
        for command in outbox:
            action = {"note.seen": "Seen", "note.archive": "Archive"}.get(command["operation"], "Pin")
            text = command.get("body", action)
            t.label(pane.content, f"Queued · {text}", role="Warn", wraplength=350,
                    justify="left").pack(anchor="w", fill="x", pady=3)
        if self.selected not in self.rows:
            self.selected = None
        self.apply_selection()
        pane.canvas.yview_moveto(position)

    def source_heading(self, parent, name, source):
        t = self.theme
        row = t.frame(parent)
        row.pack(fill="x")
        t.label(row, name, role="Accent", size="caption").pack(side="left")
        tag = {"ok": ("Current", "Good"), "stale": ("Stale", "Warn"),
               "unavailable": ("Unavailable", "Bad")}
        status, role = tag[source["status"]] if source else tag["unavailable"]
        t.label(row, status.upper(), role=role, size="small").pack(side="right")

    def source_details(self, parent, source):
        t = self.theme
        if not source:
            return
        if source["fetched_at"]:
            updated = self.local_time(source["fetched_at"], "%d %b %H:%M %Z")
            t.label(parent, f"Fetched {updated} · {source['age_seconds'] // 60} min ago",
                    role="Muted", size="small", wraplength=345).pack(anchor="w", pady=(5, 0))
        if source["observed_at"]:
            observed = self.local_time(source["observed_at"], "%d %b %H:%M %Z")
            t.label(parent, f"Model time {observed}", role="Muted", size="small").pack(anchor="w")
        if source["reason"]:
            t.label(parent, source["reason"], role="Warn", size="small", wraplength=345).pack(anchor="w")

    def weather_icon(self, parent, description):
        t = self.theme
        kind = "empty"
        if description:
            words = description.lower()
            if any(word in words for word in ("rain", "drizzle", "shower", "thunder")):
                kind = "rain"
            elif any(word in words for word in ("clear", "sunny")):
                kind = "sun"
            elif "cloud" in words or "overcast" in words:
                kind = "cloud"
        icon = tk.Canvas(parent, width=44, height=40, borderwidth=0, highlightthickness=0, bg=t.palette.card)
        colors = {"s": t.palette.text, "m": t.palette.muted, "a": t.palette.accent}
        for row, bits in enumerate(WEATHER_PIXELS[kind]):
            for col, bit in enumerate(bits):
                if bit in colors:
                    x, y = 4 + col * 5, 3 + row * 5
                    icon.create_rectangle(x, y, x + 5, y + 5, fill=colors[bit], outline="")
        return icon

    def render_briefing(self, feed, now):
        t = self.theme
        self.feed_notice.pack_forget()
        if feed and feed["demo"]:
            self.feed_notice.configure(text="DEMO BRIEFING")
            self.feed_notice.pack(fill="x", pady=(1, 4), before=self.weather_shell)
        elif feed and feed.get("providers"):
            providers = feed["providers"]
            names = f"{providers['weather']} + {providers['tfl']}".upper()
            if feed.get("weather_location"):
                names = feed["weather_location"].upper() + "  ·  " + names
            self.feed_notice.configure(text=names, wraplength=410)
            self.feed_notice.pack(fill="x", pady=(1, 4), before=self.weather_shell)
        for card in (self.weather, self.travel):
            for widget in card.winfo_children():
                widget.destroy()
        weather = visible_source(feed["weather"], now) if feed else None
        travel = visible_source(feed["tfl"], now) if feed else None
        self.source_heading(self.weather, "WEATHER", weather)
        weather_value = weather["data"] if weather else None
        row = t.frame(self.weather)
        row.pack(fill="x", pady=(3, 0))
        self.weather_icon(row, weather_value["description"] if weather_value else None).pack(side="left", padx=(0, 6))
        if weather_value:
            t.label(row, f"{weather_value['temperature_c']:g} °C", size="large").pack(side="left")
            t.label(row, weather_value["description"], role="Muted", wraplength=178,
                    justify="left").pack(side="left", padx=12)
        else:
            t.label(row, "Weather unavailable", size="heading").pack(side="left")
        self.source_details(self.weather, weather)
        self.source_heading(self.travel, "TFL LINE STATUS", travel)
        self.source_details(self.travel, travel)
        if not travel or not travel["data"]:
            t.label(self.travel, "TfL line status unavailable", size="heading").pack(anchor="w", pady=(5, 0))
            return
        for group, title, color in ((0, "AFFECTED", "Warn"), (1, "GOOD SERVICE", "Good"),
                                    (2, "STATUS UNAVAILABLE", "Muted")):
            lines = [line for line in travel["data"] if tfl_group(line["status"]) == group]
            if not lines:
                if group == 0:
                    t.label(self.travel, "No disruptions reported", role="Good", size="small").pack(anchor="w", pady=(6, 0))
                continue
            t.label(self.travel, f"{title}  ·  {len(lines)}", role=color, size="caption").pack(anchor="w", pady=(9, 1))
            for line in lines:
                row = t.frame(self.travel, "Tile", padding=(7, 3))
                row.pack(fill="x", pady=(3, 0))
                t.label(row, line["line"], face="Tile", size="caption", wraplength=158).pack(side="left")
                label = t.label(row, line["status"], face="Tile", role=color, size="small", wraplength=175,
                                justify="right")
                label.pack(side="right")

    def refresh(self):
        self.display.tick()
        board, feed, outbox, notice = self.display.inspect()
        state = (board, outbox)
        if self.notes_key != state:
            self.render_notes(board, outbox)
            self.notes_key = state
        if self.last_notice != notice:
            self.notice_text.set(notice)
            self.last_notice = notice
        online = self.display.online
        status = "Connected" if online else "Offline"
        if not online and board:
            status += f" · Saved {self.local_time(board['generated_at'], '%H:%M')}"
        self.status.configure(text=f"{self.device_label}  ·  {status}",
                              style=f"Header.{'Good' if online else 'Warn'}.TLabel")
        self.retry_button.state(["!disabled"] if self.display.last_sent else ["disabled"])
        now = datetime.now(self.tz)
        self.clock.configure(text=now.strftime("%H:%M"))
        self.date.configure(text=now.strftime("%a %d %b").upper())
        brief_key = (feed, now.replace(second=0, microsecond=0))
        if self.brief_key != brief_key:
            self.render_briefing(feed, now)
            self.brief_key = brief_key
        self.root.after(200, self.refresh)


def main():
    directory, identity = Path(sys.argv[1]), sys.argv[2]
    settings = Settings(**json.loads((directory / "settings.json").read_text(encoding="utf-8")))
    passwords = json.loads((directory / "credentials.json").read_text(encoding="utf-8"))
    display = Display(settings, identity, passwords[identity], directory / f"{identity}.json")
    root = tk.Tk()
    Window(root, directory, display, settings.devices[identity]["name"],
           os.environ.get("TOGETHER_PHONE_URL", ""), os.environ.get("TOGETHER_WIFI_JOIN", ""))
    try:
        root.mainloop()
    finally:
        display.stop()


if __name__ == "__main__":
    main()
