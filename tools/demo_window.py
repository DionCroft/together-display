"""Two touch-sized windows acting as the two simulated MQTT displays."""
import json
import os
import sys
from datetime import datetime, timedelta
from math import ceil
from pathlib import Path
import tkinter as tk
from tkinter import ttk
from zoneinfo import ZoneInfo

from services.together.briefing import tfl_group, timestamp, upcoming, visible_source
from services.together.display import Display
from services.together.mqtt import Settings
from services.together.protocol import stamp
from services.together.routines import QUIET_END, QUIET_START, SCENES, clock_minutes, local_deadline, quiet_active
from tools.connect_codes import paint
from tools.demo_theme import THEMES, ScrollPane, Theme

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
        self.quiet_file = directory / f"{display.identity}.room.json"
        self.quiet = {"start": QUIET_START, "end": QUIET_END, "enabled": True, **device.get("quiet_hours", {})}
        if self.quiet_file.exists():
            try:
                saved = json.loads(self.quiet_file.read_text(encoding="utf-8"))
                clock_minutes(saved["start"])
                clock_minutes(saved["end"])
                if type(saved["enabled"]) is bool:
                    self.quiet = saved
            except (OSError, ValueError, TypeError, KeyError):
                pass
        self.theme = Theme(root)
        self.theme_name = self.quiet.get("theme", "Dark")
        if self.theme_name not in THEMES:
            self.theme_name = "Dark"
        self.theme.apply(THEMES[self.theme_name])
        self.photo_window = None
        self.photo_job = None
        self.reminder_key = None
        self.notes_key = self.brief_key = self.commute_refresh = None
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
        self.theme_button = t.button(controls, "Theme", self.toggle_theme, "Rail")
        self.theme_button.pack(side="right")

    def build_pages(self):
        t = self.theme
        tabs = t.frame(self.root, "Screen")
        tabs.pack(fill="x", padx=14, pady=(0, 8))
        self.pages, self.tabs, self.panes = {}, {}, {}
        for index, name in enumerate(("Board", "Briefing", "Room", "Remind", "Connect")):
            self.tabs[name] = t.button(tabs, name, lambda page=name: self.show(page), "Tab")
            self.tabs[name].configure(width=0)
            self.tabs[name].grid(row=0, column=index, sticky="ew", padx=(0 if not index else 4, 0))
            tabs.columnconfigure(index, weight=1, uniform="page")
            self.pages[name] = t.frame(self.root, "Screen")
        self.build_board(self.pages["Board"])
        self.build_briefing(self.pages["Briefing"])
        self.build_room(self.pages["Room"])
        self.build_reminders(self.pages["Remind"])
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
        quick = t.frame(board)
        quick.pack(fill="x", pady=(0, 5))
        t.button(quick, "On my way", lambda: self.create("On my way"), "Rail").pack(side="left", padx=(0, 5))
        t.button(quick, "Free to talk · 1h", lambda: self.submit("status.set", minutes=60),
                 "Rail").pack(side="left")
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
        self.commute_shell, self.commute = t.panel(pane.content, inset=(10, 7))
        self.commute_shell.pack(fill="x", pady=(0, 6))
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
        presets = t.frame(lights)
        presets.pack(fill="x", pady=(7, 0))
        for name, level in SCENES.items():
            t.button(presets, name, lambda value=level: self.set_scene(value),
                     "Rail").pack(side="left", padx=(0, 6))

        shell, quiet = t.panel(pane.content, inset=10)
        shell.pack(fill="x", pady=(0, 8))
        t.label(quiet, "QUIET HOURS", role="Accent", size="caption").pack(anchor="w")
        self.quiet_message = t.label(quiet, role="Muted", size="small")
        self.quiet_message.pack(anchor="w", pady=(3, 5))
        controls = t.frame(quiet)
        controls.pack(fill="x")
        self.quiet_enabled = tk.BooleanVar(value=self.quiet["enabled"])
        ttk.Checkbutton(controls, text="Enable", variable=self.quiet_enabled).pack(side="left", padx=(0, 8))
        self.quiet_times = {}
        for key in ("start", "end"):
            t.label(controls, key.title(), size="small").pack(side="left", padx=(0, 3))
            value = self.quiet_times[key] = tk.StringVar(value=self.quiet[key])
            ttk.Entry(controls, width=5, textvariable=value, style="Note.TEntry").pack(side="left", padx=(0, 8))
        t.button(controls, "Save", self.save_quiet, "Rail").pack(side="right")
        self.quiet_error = t.label(quiet, role="Warn", size="small", wraplength=360)
        self.quiet_error.pack(anchor="w")
        shell, appearance = t.panel(pane.content, inset=10)
        shell.pack(fill="x", pady=(0, 8))
        t.label(appearance, "THEME", role="Accent", size="caption").pack(anchor="w")
        self.theme_picker = ttk.Combobox(appearance, state="readonly", values=tuple(THEMES), width=12)
        self.theme_picker.set(self.theme_name)
        self.theme_picker.pack(anchor="w", pady=(3, 0))
        self.theme_picker.bind("<<ComboboxSelected>>", lambda _: self.set_theme(self.theme_picker.get()))
        shell, environment = t.panel(pane.content, inset=13)
        shell.pack(fill="x")
        t.label(environment, "ENVIRONMENT", role="Accent", size="caption").pack(anchor="w")
        t.label(environment, "Sensor not connected", size="heading").pack(anchor="w", pady=(5, 0))

    def save_quiet(self):
        new = {key: value.get() for key, value in self.quiet_times.items()}
        new["enabled"] = self.quiet_enabled.get()
        new["theme"] = self.theme_name
        try:
            if clock_minutes(new["start"]) == clock_minutes(new["end"]):
                raise ValueError("Choose different start and end times")
            temp = self.quiet_file.with_suffix(".tmp")
            temp.write_text(json.dumps(new), encoding="utf-8")
            temp.replace(self.quiet_file)
        except (ValueError, OSError) as exc:
            self.quiet_error.configure(text=str(exc))
            return
        self.quiet = new
        self.quiet_error.configure(text="Saved on this display")

    def set_scene(self, level):
        self.slider.set(level)
        if not self.lamp_on:
            self.toggle_lamp()

    def build_reminders(self, page):
        t = self.theme
        shell, panel = t.panel(page, inset=9)
        shell.pack(fill="both", expand=True)
        t.label(panel, "SHARED REMINDERS", role="Accent", size="caption").pack(anchor="w")
        top = t.frame(panel)
        top.pack(fill="x", pady=(5, 3))
        self.remind_body = ttk.Entry(top, style="Note.TEntry", width=18)
        self.remind_body.pack(side="left", expand=True, fill="x")
        t.button(top, "Schedule", self.create_reminder, "Rail").pack(side="right", padx=(6, 0))
        top = t.frame(panel)
        top.pack(fill="x", pady=(0, 4))
        self.remind_when = ttk.Entry(top, style="Note.TEntry", width=19)
        self.remind_when.insert(0, (datetime.now(self.tz) + timedelta(minutes=15)).strftime("%Y-%m-%d %H:%M"))
        self.remind_when.pack(side="left", fill="x", expand=True)
        self.remind_target = ttk.Combobox(top, values=("Both homes", "This home", "Other home"),
                                         state="readonly", width=12)
        self.remind_target.current(0)
        self.remind_target.pack(side="right", padx=(6, 0))
        t.label(panel, "Date and local time · YYYY-MM-DD HH:MM", size="small", role="Muted").pack(anchor="w")
        t.label(panel, textvariable=self.notice_text, size="small", role="Warn",
                wraplength=370).pack(side="bottom", fill="x")
        self.panes["Remind"] = ScrollPane(panel, t, "Card")
        self.panes["Remind"].frame.pack(fill="both", expand=True, pady=(7, 0))

    def create_reminder(self):
        try:
            due = local_deadline(self.remind_when.get().strip().replace(" ", "T"), self.tz)
        except ValueError as exc:
            self.notice_text.set(str(exc))
            return
        target = ("both", "self", "partner")[self.remind_target.current()]
        if self.submit("reminder.create", body=self.remind_body.get(), due_at=stamp(due), target=target):
            self.remind_body.delete(0, tk.END)

    def render_reminders(self, board, outbox, due):
        t = self.theme
        pane = self.panes["Remind"]
        position = pane.canvas.yview()[0]
        for widget in pane.content.winfo_children():
            widget.destroy()
        reminders = [r for r in (board or {}).get("reminders", [])
                     if (r["recipient"] in ("both", self.display.person) or r["author_id"] == self.display.person)
                     and timestamp(r["expires_at"]) > datetime.now(self.tz)]
        for reminder in sorted(reminders, key=lambda row: (row["note_id"] not in due, row["due_at"])):
            box = t.frame(pane.content, "Tile", padding=(7, 5))
            box.pack(fill="x", pady=(0, 5))
            active = reminder["note_id"] in due
            target = reminder["recipient"]
            audience = "Both homes" if target == "both" else self.names.get(target, target)
            when = self.local_time(reminder["due_at"])
            header = t.frame(box, "Tile")
            header.pack(fill="x")
            t.label(header, f"{'DUE · ' if active else ''}{when} · {audience}", face="Tile",
                    role="Warn" if active else "Accent", size="small").pack(side="left")
            if active:
                t.button(header, "Seen", lambda key=reminder["note_id"]: self.submit("note.seen", note_id=key),
                         "Rail").pack(side="right")
            t.label(box, reminder["body"], face="Tile", wraplength=328, justify="left").pack(anchor="w")
            ack = [self.names.get(person, person) for person, at in reminder["seen_at"].items() if at]
            if ack:
                t.label(box, "Seen by " + ", ".join(ack), face="Tile", size="small", role="Good").pack(anchor="w")
        if not reminders:
            t.label(pane.content, "No active reminders", role="Muted").pack(anchor="w", pady=8)
        for item in outbox:
            if item["operation"] == "reminder.create":
                t.label(pane.content, "Queued · " + item["body"], role="Warn", wraplength=350).pack(anchor="w")
        self.tabs["Remind"].configure(text=f"Remind ({len(due)})" if due else "Remind")
        pane.canvas.yview_moveto(position)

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
        names = tuple(THEMES)
        self.set_theme(names[(names.index(self.theme_name) + 1) % len(names)])

    def set_theme(self, name):
        self.theme_name = name
        self.theme_picker.set(name)
        self.theme.apply(THEMES[name])
        self.quiet["theme"] = name
        try:
            temp = self.quiet_file.with_suffix(".tmp")
            temp.write_text(json.dumps(self.quiet), encoding="utf-8")
            temp.replace(self.quiet_file)
        except OSError:
            self.notice_text.set("Could not save theme")
        for pane in self.panes.values():
            pane.apply(self.theme)
        self.brief_key = self.commute_refresh = None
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

    def open_photo(self, note):
        if self.photo_window is not None:
            self.close_photo()
        self.select(note["note_id"])
        self.photo_id = note["note_id"]
        self.display.open_photo(note)
        window = self.photo_window = tk.Toplevel(self.root)
        window.title("Together Display | Photo")
        window.geometry(f"480x480+{self.root.winfo_x()}+{self.root.winfo_y()}")
        window.transient(self.root)
        window.protocol("WM_DELETE_WINDOW", self.close_photo)
        frame = self.theme.frame(window, "Screen", padding=8)
        frame.pack(fill="both", expand=True)
        row = self.theme.frame(frame, "Screen")
        row.pack(fill="x")
        self.theme.button(row, "Back", self.close_photo, "Rail").pack(side="left")
        self.photo_seen = None
        if not note["seen_at"].get(self.display.person):
            self.photo_seen = self.theme.button(row, "Seen", lambda: self.see_photo(note["note_id"]), "Primary")
            self.photo_seen.pack(side="right")
            self.photo_seen.state(["disabled"])
        self.photo_label = self.theme.label(frame, "Loading photo", face="Screen")
        self.photo_label.pack(expand=True)
        self.photo_image = None
        self.photo_tick()

    def see_photo(self, note_id):
        if self.submit("note.seen", note_id=note_id):
            self.close_photo()

    def close_photo(self):
        self.display.close_photo()
        if self.photo_window is not None:
            if self.photo_job is not None:
                self.photo_window.after_cancel(self.photo_job)
                self.photo_job = None
            self.photo_window.destroy()
            self.photo_window = None

    def photo_tick(self):
        self.photo_job = None
        status, path = self.display.photo_status()
        if path is not None:
            from PIL import Image, ImageTk
            try:
                with Image.open(path) as photo:
                    photo.thumbnail((448, 400))
                    self.photo_image = ImageTk.PhotoImage(photo)
                self.photo_label.configure(text="", image=self.photo_image)
                if self.photo_seen is not None:
                    self.photo_seen.state(["!disabled"])
            except (OSError, ValueError):
                self.photo_label.configure(text="Could not open photo")
        else:
            self.photo_label.configure(text=status if self.display.online else "Photo waiting for connection")
            if status == "Loading photo":
                self.photo_job = self.photo_window.after(150, self.photo_tick)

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

    def render_notes(self, board, outbox, now):
        t = self.theme
        pane = self.panes["Board"]
        position = pane.canvas.yview()[0]
        for widget in pane.content.winfo_children():
            widget.destroy()
        notes = (board or {}).get("notes", [])
        if self.photo_window is not None and board and not any(note["note_id"] == self.photo_id for note in notes):
            self.close_photo()
        updates = [row for row in (board or {}).get("updates", []) if timestamp(row["expires_at"]) > now]
        self.rows.clear()
        self.count.configure(text=f"{len(notes)} pinned")
        for note in updates + notes:
            note_id = note["note_id"]
            border = t.frame(pane.content, "Tile", padding=2, takefocus=True)
            border.pack(fill="x", pady=(0, 5))
            card = t.frame(border, "Tile", padding=(7, 5))
            card.pack(fill="x")
            author = self.names.get(note["author_id"], note["author_id"])
            time = (f"until {self.local_time(note['expires_at'], '%H:%M')}" if "expires_at" in note
                    else self.local_time(note["created_at"]))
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
            if "photo" in note:
                t.button(card, "Open photo", lambda item=note: self.open_photo(item), "Rail").pack(anchor="w", pady=3)
            self.rows[note_id] = (border, note)
        if not notes and not updates and not outbox:
            t.label(pane.content, "No pinned notes", role="Muted").pack(anchor="w", pady=13)
        for command in outbox:
            if command["operation"] == "reminder.create":
                continue
            action = {"note.seen": "Seen", "note.archive": "Archive",
                      "status.set": "Free to talk"}.get(command["operation"], "Pin")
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

    def render_commute(self, feed, now):
        t = self.theme
        for widget in self.commute.winfo_children():
            widget.destroy()
        raw = feed.get("commute") if feed else None
        source = visible_source(raw, now) if raw else None
        self.source_heading(self.commute, "NEXT TRAINS", source)
        if not raw:
            t.label(self.commute, "No saved commute", role="Muted").pack(anchor="w", pady=(5, 0))
            return
        t.label(self.commute, f"{raw['station']} · {raw['direction']}", size="heading",
                wraplength=385).pack(anchor="w", pady=(4, 4))
        trains = upcoming(source["data"], now) if source["status"] == "ok" and source["data"] else []
        if not trains:
            message = "No upcoming trains reported" if source["status"] == "ok" else "Arrival predictions unavailable"
            t.label(self.commute, message, role="Muted").pack(anchor="w")
        for train in trains:
            minutes = ceil((timestamp(train["at"]) - now).total_seconds() / 60)
            row = t.frame(self.commute, "Tile", padding=(6, 3))
            row.pack(fill="x", pady=(0, 3))
            t.label(row, train["destination"], face="Tile", wraplength=280).pack(side="left")
            t.label(row, f"{minutes} min", face="Tile", role="Accent", size="caption").pack(side="right")
        alerts_fetched = timestamp(raw.get("alerts_fetched_at"))
        stale_alerts = (raw.get("alerts_status") == "stale"
                        or (alerts_fetched and (now - alerts_fetched).total_seconds()
                            >= feed["tfl"]["stale_after_seconds"]))
        if stale_alerts:
            t.label(self.commute, "Saved route status · stale", role="Warn", size="small").pack(anchor="w")
        elif not raw["alerts"]:
            t.label(self.commute, "Route status unavailable", role="Muted", size="small").pack(anchor="w")
        for alert in raw["alerts"]:
            t.label(self.commute, f"{alert['line']} · {alert['status']}",
                    role={0: "Warn", 1: "Good", 2: "Muted"}[tfl_group(alert["status"])],
                    size="small", wraplength=380).pack(anchor="w")
        self.source_details(self.commute, source)

    def render_briefing(self, feed, now):
        t = self.theme
        self.feed_notice.pack_forget()
        if feed and feed["demo"]:
            self.feed_notice.configure(text="DEMO BRIEFING")
            self.feed_notice.pack(fill="x", pady=(1, 4), before=self.commute_shell)
        elif feed and feed.get("providers"):
            providers = feed["providers"]
            names = f"{providers['weather']} + {providers['tfl']}".upper()
            if feed.get("weather_location"):
                names = feed["weather_location"].upper() + "  ·  " + names
            self.feed_notice.configure(text=names, wraplength=410)
            self.feed_notice.pack(fill="x", pady=(1, 4), before=self.commute_shell)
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
        now = datetime.now(self.tz)
        updates = (board or {}).get("updates", [])
        expired = tuple(item["note_id"] for item in updates if now >= timestamp(item["expires_at"]))
        state = (board, outbox, expired)
        if self.notes_key != state:
            self.render_notes(board, outbox, now)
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
        due = frozenset(item["note_id"] for item in (board or {}).get("reminders", [])
                        if item["recipient"] in ("both", self.display.person)
                        and not item["seen_at"].get(self.display.person)
                        and timestamp(item["due_at"]) <= now < timestamp(item["expires_at"]))
        elapsed = tuple(item["note_id"] for item in (board or {}).get("reminders", [])
                        if timestamp(item["expires_at"]) <= now)
        reminders = (board, outbox, due, elapsed)
        if self.reminder_key != reminders:
            self.render_reminders(board, outbox, due)
            self.reminder_key = reminders
        start, end = (clock_minutes(self.quiet[key]) for key in ("start", "end"))
        quiet = quiet_active(now, start, end, self.quiet["enabled"])
        self.quiet_message.configure(text=f"{self.quiet['start']}–{self.quiet['end']} · "
                                     + ("Active" if quiet else "Scheduled" if self.quiet["enabled"] else "Off")
                                     + " · Simulated screen")
        self.date.configure(style=f"Header.{'Muted' if quiet else 'Accent'}.TLabel")
        self.clock.configure(text=now.strftime("%H:%M"))
        self.date.configure(text=now.strftime("%a %d %b").upper())
        commute_key = (feed.get("commute") if feed else None, int(now.timestamp()) // 5)
        if self.commute_refresh != commute_key:
            self.render_commute(feed, now)
            self.commute_refresh = commute_key
        brief_key = ({k: v for k, v in feed.items() if k != "commute"} if feed else None,
                     int(now.timestamp()) // 60)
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
