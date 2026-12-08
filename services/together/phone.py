"""Private LAN forms for sending notes and scheduling shared reminders."""
import hashlib
import html
import ipaddress
import re
import sqlite3
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from urllib.parse import parse_qs
from uuid import uuid4
from zoneinfo import ZoneInfo

from .protocol import MAX_CHARS, MAX_REMINDER_CHARS, stamp, uuid_id
from .routines import local_deadline

TOKEN = re.compile(r"[A-Za-z0-9_-]{24,64}")
MAX_FORM_BYTES = 2400

PAGE = """<!doctype html>
<html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Together Display | {action}</title>
<style>
  * {{box-sizing:border-box}}
  body {{margin:0;padding:1rem;background:#111b16;color:#ffe7b0;font:17px system-ui,sans-serif}}
  main {{max-width:28rem;margin:5vh auto;background:#3a2518;padding:1.25rem;
         border:2px solid #c77d33;box-shadow:4px 4px #050302}}
  h1 {{font:700 1.35rem monospace;margin:0 0 .25rem}}
  p {{color:#ffe7b0;margin:.65rem 0 1.1rem}}
  label,button {{font:700 1rem monospace}}
  textarea {{display:block;width:100%;min-height:6rem;margin:.5rem 0 1rem;padding:.65rem;
            border:1px solid #c77d33;background:#2b1b13;color:#ffe7b0;font:inherit}}
  button {{padding:.7rem 1rem;min-height:44px;background:#f2b84b;color:#111b16;border:0}}
  a {{color:#ffc45b}}
  input,select {{display:block;width:100%;min-height:44px;margin:.4rem 0 1rem;font:inherit}}
  :is(textarea,button,input,select,a):focus-visible {{outline:2px solid #ffe7b0;outline-offset:3px}}
  .notice {{color:{color};margin-bottom:1rem}}
</style>
<main><h1>Together Display</h1><p>{action} as {name}</p>{notice}
<form method="post" action="{path}">
  <label for="body">Message</label>
  <textarea name="body" id="body" rows="4" maxlength="{limit}" required>{body}</textarea>
  <input type="hidden" name="request_id" value="{request_id}">
  {schedule}
  <button type="submit">{action}</button>
</form>
<p><a href="{other_path}">{other_action}</a></p>
</main></html>
"""

SCHEDULE = """<label for="due">Local time ({zone})</label>
  <input name="due" id="due" type="datetime-local" required>
  <label for="target">Show on</label>
  <select name="target" id="target">
    <option value="both">Both homes</option>
    <option value="self">This home</option>
    <option value="partner">Other home</option>
  </select>"""
ERRORS = {
    "invalid_due_time": "Choose a future time within 30 days.",
    "reminders_full": "The board has eight active reminders.",

    "board_full": "The board is full. Archive a note and try again.",
    "invalid_command": "Enter a message of up to 160 characters.",
    "request_id_reused": "The form has already been used. Try again.",
    "snapshot_full": "The board is full. Archive a note and try again.",
}


def private_ipv4(value):
    try:
        if not isinstance(value, str):
            raise ValueError("Address must be text")
        address = ipaddress.IPv4Address(value)
    except (ValueError, TypeError):
        raise ValueError("Choose a private or loopback IPv4 address for phone access") from None
    if address.is_unspecified or not address.is_private:
        raise ValueError("Choose a private or loopback IPv4 address for phone access")
    return str(address)


class PhoneForm(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(5)
        super().setup()

    def log_message(self, *_args):
        pass  # Browser URLs contain private bearer tokens.

    def reply(self, status, content, kind="text/html"):
        data = content.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(data)

    def show_form(self, name, status=200, notice="", body=""):
        color = "#86efac" if status == 200 else "#fca5a5"
        message = f'<p class="notice" role="status">{html.escape(notice)}</p>' if notice else ""
        remind = self.path.startswith("/remind/")
        zone = self.server.links[self.path][3]
        other = "send" if remind else "remind"
        self.reply(status, PAGE.format(name=html.escape(name), notice=message, color=color,
                                       path=html.escape(self.path), body=html.escape(body),
                                       action="Schedule reminder" if remind else "Pin a note",
                                       other_path=f"/{other}/{self.path.rsplit('/', 1)[-1]}",
                                       other_action="Pin a note" if remind else "Schedule reminder",
                                       schedule=SCHEDULE.format(zone=html.escape(zone.key)) if remind else "",
                                       limit=MAX_REMINDER_CHARS if remind else MAX_CHARS, request_id=uuid4()))

    def do_GET(self):
        identity = self.server.links.get(self.path)
        if identity is None:
            self.reply(404, "This message link is unavailable.", "text/plain")
            return
        self.show_form(identity[0])

    def do_POST(self):
        identity = self.server.links.get(self.path)
        if identity is None:
            self.reply(404, "This message link is unavailable.", "text/plain")
            return
        name, device, person, zone = identity
        remind = self.path.startswith("/remind/")
        fields = {"request_id", "body", "due", "target"} if remind else {"request_id", "body"}
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if (not 0 < size <= MAX_FORM_BYTES
                    or self.headers.get_content_type() != "application/x-www-form-urlencoded"):
                raise ValueError("invalid form size")
            payload = self.rfile.read(size)
            if len(payload) != size:
                raise ValueError("incomplete form")
            form = parse_qs(payload.decode("ascii"), errors="strict",
                           strict_parsing=True, keep_blank_values=True, max_num_fields=len(fields))
            if form.keys() != fields or not uuid_id(form["request_id"][0]):
                raise ValueError("invalid form fields")
        except (ValueError, UnicodeError):
            self.show_form(name, 400, "Check the fields and try again.")
            return
        bridge = self.server.bridge
        body = form["body"][0].replace("\r\n", "\n")
        request = {"schema_version": 1, "device_id": device, "board_id": bridge.settings.board,
                   "request_id": form["request_id"][0], "operation": "note.create", "body": body}
        if remind:
            try:
                due = local_deadline(form["due"][0], zone)
            except ValueError as exc:
                self.show_form(name, 400, str(exc), body)
                return
            request.update(operation="reminder.create", due_at=stamp(due), target=form["target"][0])
        try:
            result = bridge.board.apply(request, device, person)
            if result["status"] == "accepted":
                # The bridge heartbeat also republishes the persisted snapshot.
                bridge.send_state()
        except sqlite3.Error:
            self.show_form(name, 503, "The board is temporarily unavailable. Try again.", body)
            return
        if result["status"] == "accepted":
            self.show_form(name, notice="Reminder scheduled" if remind else "Note pinned")
        else:
            error = result["error"]
            message = ("Enter a reminder of up to 80 characters and choose a home." if remind and error == "invalid_command"
                       else ERRORS.get(error, "The request could not be saved."))
            self.show_form(name, 409, message, body)


class PhoneServer(HTTPServer):
    allow_reuse_address = True

    def __init__(self, bridge, config):
        if not isinstance(config, dict):
            raise ValueError("Phone form configuration must be a JSON object")
        address = private_ipv4(config.get("bind"))
        port, tokens = config.get("port"), config.get("tokens")
        if type(port) is not int or not 0 <= port <= 65535:
            raise ValueError("Set a valid phone form port")
        if (not isinstance(tokens, dict) or not tokens or tokens.keys() - bridge.settings.devices.keys()
                or any(not isinstance(token, str) or not TOKEN.fullmatch(token) for token in tokens.values())
                or len(set(tokens.values())) != len(tokens)):
            raise ValueError("Configure a different private phone token for each enabled display")
        self.bridge, self.links = bridge, {}
        for key, token in tokens.items():
            device = bridge.settings.devices[key]
            principal = "phone-" + hashlib.sha256(key.encode()).hexdigest()[:24]
            zone = ZoneInfo(device.get("timezone", "Europe/London"))
            identity = (device.get("name", key), principal, device["person"], zone)
            self.links[f"/send/{token}"] = identity
            self.links[f"/remind/{token}"] = identity
        super().__init__((address, port), PhoneForm)

    def start(self):
        self.thread = Thread(target=self.serve_forever, name="phone-form", daemon=True)
        self.thread.start()

    def close(self):
        self.shutdown()
        self.server_close()
        self.thread.join()
