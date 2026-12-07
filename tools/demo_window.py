"""Two separate windows acting as the two simulated MQTT displays."""
import json
import sys
import tkinter as tk
from pathlib import Path
from tkinter import ttk
from zoneinfo import ZoneInfo
from datetime import datetime

from services.together.briefing import visible_source
from services.together.display import Display
from services.together.mqtt import Settings


class Window:
    def __init__(self, root, directory, display, name):
        self.root, self.display, self.directory = root, display, directory
        self.tz = ZoneInfo(display.settings.devices[display.identity].get("timezone", "Europe/London"))
        self.last = None
        root.title(f"Together Display | {name}")
        root.geometry("480x500+" + ("75" if display.identity == "display-a" else "580") + "+100")
        ttk.Label(root, text=f"{name}  •  SIMULATED", font=("Segoe UI", 16, "bold")).pack(pady=(12, 4))
        self.status = ttk.Label(root)
        self.status.pack()
        tabs = ttk.Notebook(root)
        tabs.pack(fill="both", expand=True, padx=10, pady=8)
        board = ttk.Frame(tabs)
        brief = ttk.Frame(tabs, padding=14)
        room = ttk.Frame(tabs, padding=14)
        for label, view in (("Board", board), ("Briefing", brief), ("Room", room)):
            tabs.add(view, text=label)
        row = ttk.Frame(board)
        row.pack(fill="x", pady=6)
        self.entry = ttk.Entry(row, font=("Segoe UI", 12))
        self.entry.pack(side="left", expand=True, fill="x", padx=5)
        self.entry.bind("<Return>", lambda _: self.create())
        ttk.Button(row, text="Pin", command=self.create).pack(side="right", padx=5)
        ttk.Button(board, text="Home by seven", command=lambda: self.create("Home by seven")).pack()
        self.notes = tk.Listbox(board, font=("Segoe UI", 11), activestyle="none")
        self.notes.pack(fill="both", expand=True, padx=5, pady=5)
        actions = ttk.Frame(board)
        actions.pack(pady=4)
        ttk.Button(actions, text="Seen", command=lambda: self.on_note("note.seen")).pack(side="left", padx=3)
        ttk.Button(actions, text="Archive", command=lambda: self.on_note("note.archive")).pack(side="left", padx=3)
        self.notice = ttk.Label(board, wraplength=430)
        self.notice.pack()
        self.brief = ttk.Label(brief, wraplength=400, justify="left")
        self.brief.pack(anchor="nw")
        ttk.Label(room, text="Sensor not connected").pack(anchor="nw", pady=5)
        self.bulb = tk.BooleanVar()
        ttk.Checkbutton(room, variable=self.bulb, text="Simulated lamp power").pack(anchor="nw", pady=6)
        ttk.Scale(room, from_=1, to=100, value=70).pack(fill="x")
        ttk.Label(room, text="Simulated lamp brightness").pack(anchor="nw")
        controls = ttk.Frame(root)
        controls.pack(pady=(0, 10))
        self.offline = ttk.Button(controls, text="Disconnect", command=self.toggle)
        self.offline.pack(side="left")
        ttk.Button(controls, text="Retry last request", command=self.retry).pack(side="left", padx=4)
        if display.identity == "display-a":
            ttk.Button(controls, text="Restart bridge", command=lambda: (directory / "restart").touch()).pack(side="left")
        root.protocol("WM_DELETE_WINDOW", root.destroy)
        self.rows = []
        display.start()
        self.refresh()

    def submit(self, operation, **data):
        try:
            self.display.submit(operation, **data)
        except (ValueError, OSError) as exc:
            self.notice.configure(text=str(exc))
            return False
        return True

    def create(self, text=None):
        if self.submit("note.create", body=text if text is not None else self.entry.get()):
            self.entry.delete(0, tk.END)

    def on_note(self, operation):
        selected = self.notes.curselection()
        if not selected or selected[0] >= len(self.rows):
            return
        note = self.rows[selected[0]]
        data = {"note_id": note["note_id"]}
        if operation == "note.archive":
            data["expected_revision"] = note["revision"]
        self.submit(operation, **data)

    def retry(self):
        if self.display.last_sent:
            try:
                self.display.queue(self.display.last_sent)
            except (ValueError, OSError) as exc:
                self.notice.configure(text=str(exc))

    def toggle(self):
        if self.display.client:
            self.display.stop()
            self.offline.configure(text="Reconnect")
        else:
            self.display.start()
            self.offline.configure(text="Disconnect")

    def refresh(self):
        self.display.tick()
        board, feed, outbox, notice = self.display.inspect()
        state = (board, outbox, notice)
        if self.last != state:
            selection = self.notes.curselection()
            self.rows = (board or {}).get("notes", [])
            self.notes.delete(0, tk.END)
            names = {d["person"]: d["name"][-1] for d in self.display.settings.devices.values()}
            for note in self.rows:
                seen = ", ".join(names[p] for p, at in note["seen_at"].items() if at)
                body = note["body"].replace("\n", " ")
                self.notes.insert(tk.END, f"{names[note['author_id']]} | {body}" + (f"  [Seen by {seen}]" if seen else ""))
            for command in outbox:
                self.notes.insert(tk.END, f"Queued | {command.get('body', command['operation'])}")
            if selection and selection[0] < len(self.rows):
                self.notes.selection_set(selection[0])
            self.notice.configure(text=notice)
            self.last = state
        status = "Connected" if self.display.online else "Offline"
        if not self.display.online and board:
            status += f"  •  Saved board · {self.local_time(board['generated_at'])}"
        self.status.configure(text=status)
        self.brief.configure(text=self.briefing(feed))
        self.root.after(200, self.refresh)

    def local_time(self, timestamp):
        return datetime.fromisoformat(timestamp).astimezone(self.tz).strftime("%d %b %H:%M %Z")

    def briefing(self, feed):
        if not feed:
            return "Weather unavailable\n\nTfL line status unavailable"
        lines = ["DEMO BRIEFING" if feed["demo"] else ""]
        for name, label in (("weather", "Weather"), ("tfl", "TfL line status")):
            source = visible_source(feed[name])
            lines.append(f"\n{label} · {source['status']}")
            if source["fetched_at"]:
                lines.append(f"Fetched {self.local_time(source['fetched_at'])} · {source['age_seconds'] // 60} min ago")
            if source["observed_at"]:
                lines.append(f"Source time {self.local_time(source['observed_at'])}")
            if source["data"] and name == "weather":
                weather = source["data"]
                lines.append(f"{weather['temperature_c']} °C · {weather['description']}")
            elif source["data"]:
                lines += [f"{line['line']} · {line['status']}" for line in source["data"]]
            if source["reason"]:
                lines.append(source["reason"])
        return "\n".join(lines).lstrip()


def main():
    directory, identity = Path(sys.argv[1]), sys.argv[2]
    settings = Settings(**json.loads((directory / "settings.json").read_text(encoding="utf-8")))
    passwords = json.loads((directory / "credentials.json").read_text(encoding="utf-8"))
    display = Display(settings, identity, passwords[identity], directory / f"{identity}.json")
    root = tk.Tk()
    Window(root, directory, display, settings.devices[identity]["name"])
    try:
        root.mainloop()
    finally:
        display.stop()


if __name__ == "__main__":
    main()
