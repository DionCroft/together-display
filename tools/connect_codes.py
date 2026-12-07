"""Payloads and rendering for phone connection QR codes."""
import json
import re

WIFI_SPECIAL = re.compile(r'[\\;,":]')


def wifi_join(data):
    if not isinstance(data, dict) or data.keys() - {"ssid", "password", "hidden"}:
        raise ValueError("Wi-Fi QR settings use ssid, password and optional hidden")
    ssid, password, hidden = data.get("ssid"), data.get("password", ""), data.get("hidden", False)
    if (not isinstance(ssid, str) or not ssid.isprintable() or not 1 <= len(ssid.encode()) <= 32
            or not isinstance(password, str) or (password and not password.isprintable())
            or type(hidden) is not bool):
        raise ValueError("Wi-Fi QR needs a printable network name and password")
    length = len(password.encode())
    if password and not (8 <= length <= 63 or re.fullmatch(r"[a-fA-F0-9]{64}", password)):
        raise ValueError("Wi-Fi password must be 8–63 bytes or a 64-digit hex key")

    def escape(value):
        return WIFI_SPECIAL.sub(lambda match: "\\" + match.group(), value)

    params = [f"S:{escape(ssid)}", "T:WPA" if password else "T:nopass"]
    if password:
        params.append(f"P:{escape(password)}")
    if hidden:
        params.append("H:true")
    return "WIFI:" + ";".join(params) + ";;"


def wifi_codes(path, devices):
    if path is None:
        return {}
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or data.keys() - devices.keys():
        raise ValueError("Wi-Fi QR file must contain display-a and/or display-b objects")
    return {device: wifi_join(settings) for device, settings in data.items()}


def matrix(payload):
    import qrcode

    code = qrcode.QRCode(border=4)
    code.add_data(payload)
    code.make(fit=True)
    return code.get_matrix()


def paint(canvas, payload, size=192):
    modules = matrix(payload)
    scale = size // len(modules)
    if scale < 2:
        raise ValueError("Connection code will not fit the display")
    offset = (size - scale * len(modules)) // 2
    canvas.delete("all")
    for y, row in enumerate(modules):
        for x, enabled in enumerate(row):
            if enabled:
                left, top = offset + x * scale, offset + y * scale
                canvas.create_rectangle(left, top, left + scale, top + scale, outline="", fill="black")
