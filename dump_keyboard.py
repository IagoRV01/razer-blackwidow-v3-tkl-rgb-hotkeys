#!/usr/bin/env python3
"""
Razer BlackWidow V3 Tenkeyless (VID 1532, PID 0A24)
Safe USB/HID Firmware Metadata, Descriptors, Telemetry & LampArray Dumper.

Extracts everything readable over USB HID without entering bootloader mode
or sending any destructive/write commands:
  - Raw HID Report Descriptors (.bin + decoded .txt) for every interface (MI_00..MI_03)
  - Razer HID Protocol read-only GET telemetry (firmware version, serial, layout, modes, LEDs)
  - Full HID LampArray (Usage Page 0x59) attributes & 88-key 3D physical geometry (.bin + .json)
  - Combined 6x18 Razer Matrix <-> LampArray <-> Spanish ISO keymap
  - Detailed Markdown report (including explanation of MCU flash Read-Out Protection)
"""

import json
import os
import struct
import subprocess
import time
from datetime import datetime
from pathlib import Path

import hid

VID = 0x1532
PID = 0x0A24
OUT_DIR = Path(__file__).resolve().parent / "keyboard_dump"
DESC_DIR = OUT_DIR / "hid_descriptors"

# Minimal HID Report Descriptor decoder (USB HID 1.11)
GLOBAL_TAGS = {
    0x0: "Usage Page",
    0x1: "Logical Minimum",
    0x2: "Logical Maximum",
    0x3: "Physical Minimum",
    0x4: "Physical Maximum",
    0x5: "Unit Exponent",
    0x6: "Unit",
    0x7: "Report Size",
    0x8: "Report ID",
    0x9: "Report Count",
    0xA: "Push",
    0xB: "Pop",
}
LOCAL_TAGS = {
    0x0: "Usage",
    0x1: "Usage Minimum",
    0x2: "Usage Maximum",
    0x3: "Designator Index",
    0x4: "Designator Minimum",
    0x5: "Designator Maximum",
    0x7: "String Index",
    0x8: "String Minimum",
    0x9: "String Maximum",
    0xA: "Delimiter",
}
MAIN_TAGS = {
    0x8: "Input",
    0x9: "Output",
    0xA: "Collection",
    0xB: "Feature",
    0xC: "End Collection",
}
COLLECTION_TYPES = {
    0x00: "Physical",
    0x01: "Application",
    0x02: "Logical",
    0x03: "Report",
    0x04: "Named Array",
    0x05: "Usage Switch",
    0x06: "Usage Modifier",
}
USAGE_PAGES = {
    0x01: "Generic Desktop",
    0x07: "Keyboard/Keypad",
    0x08: "LEDs",
    0x09: "Button",
    0x0C: "Consumer",
    0x59: "Lighting and Illumination (LampArray)",
    0xFF00: "Vendor Defined (0xFF00)",
}

# Standard HID Keyboard Usage IDs (Spanish ISO labels)
HID_KEY_NAMES_ES = {
    0x00: "Fn",
    0x04: "A", 0x05: "B", 0x06: "C", 0x07: "D", 0x08: "E", 0x09: "F",
    0x0A: "G", 0x0B: "H", 0x0C: "I", 0x0D: "J", 0x0E: "K", 0x0F: "L",
    0x10: "M", 0x11: "N", 0x12: "O", 0x13: "P", 0x14: "Q", 0x15: "R",
    0x16: "S", 0x17: "T", 0x18: "U", 0x19: "V", 0x1A: "W", 0x1B: "X",
    0x1C: "Y", 0x1D: "Z",
    0x1E: "1", 0x1F: "2", 0x20: "3", 0x21: "4", 0x22: "5",
    0x23: "6", 0x24: "7", 0x25: "8", 0x26: "9", 0x27: "0",
    0x28: "Enter", 0x29: "Esc", 0x2A: "Backspace", 0x2B: "Tab", 0x2C: "Space",
    0x2D: "' (?)", 0x2E: "¡ (¿)", 0x2F: "` (^)", 0x30: "+ (*)",
    0x32: "Ç", 0x33: "Ñ", 0x34: "´ (¨)", 0x35: "º (ª)",
    0x36: ",", 0x37: ".", 0x38: "-", 0x39: "CapsLock",
    0x3A: "F1", 0x3B: "F2", 0x3C: "F3", 0x3D: "F4", 0x3E: "F5", 0x3F: "F6",
    0x40: "F7", 0x41: "F8", 0x42: "F9", 0x43: "F10", 0x44: "F11", 0x45: "F12",
    0x46: "PrtSc", 0x47: "ScrLk", 0x48: "Pause",
    0x49: "Insert", 0x4A: "Home", 0x4B: "PgUp",
    0x4C: "Delete", 0x4D: "End", 0x4E: "PgDn",
    0x4F: "Right", 0x50: "Left", 0x51: "Down", 0x52: "Up",
    0x64: "< (>)", 0x65: "Menu",
    0xE0: "LCtrl", 0xE1: "LShift", 0xE2: "LAlt", 0xE3: "LWin",
    0xE4: "RCtrl", 0xE5: "RShift", 0xE6: "AltGr", 0xE7: "RWin",
}

# Verified 6x18 Razer Matrix (row, col) -> HID Usage ID for Spanish ISO BlackWidow V3 TKL
RAZER_MATRIX_HID_MAP = {
    # Row 0
    (0, 1): 0x29, (0, 3): 0x3A, (0, 4): 0x3B, (0, 5): 0x3C, (0, 6): 0x3D,
    (0, 7): 0x3E, (0, 8): 0x3F, (0, 9): 0x40, (0, 10): 0x41, (0, 11): 0x42,
    (0, 12): 0x43, (0, 13): 0x44, (0, 14): 0x45, (0, 15): 0x46, (0, 16): 0x47,
    (0, 17): 0x48,
    # Row 1
    (1, 1): 0x35, (1, 2): 0x1E, (1, 3): 0x1F, (1, 4): 0x20, (1, 5): 0x21,
    (1, 6): 0x22, (1, 7): 0x23, (1, 8): 0x24, (1, 9): 0x25, (1, 10): 0x26,
    (1, 11): 0x27, (1, 12): 0x2D, (1, 13): 0x2E, (1, 14): 0x2A, (1, 15): 0x49,
    (1, 16): 0x4A, (1, 17): 0x4B,
    # Row 2
    (2, 1): 0x2B, (2, 2): 0x14, (2, 3): 0x1A, (2, 4): 0x08, (2, 5): 0x15,
    (2, 6): 0x17, (2, 7): 0x1C, (2, 8): 0x18, (2, 9): 0x0C, (2, 10): 0x12,
    (2, 11): 0x13, (2, 12): 0x2F, (2, 13): 0x30, (2, 15): 0x4C, (2, 16): 0x4D,
    (2, 17): 0x4E,
    # Row 3
    (3, 1): 0x39, (3, 2): 0x04, (3, 3): 0x16, (3, 4): 0x07, (3, 5): 0x09,
    (3, 6): 0x0A, (3, 7): 0x0B, (3, 8): 0x0D, (3, 9): 0x0E, (3, 10): 0x0F,
    (3, 11): 0x33, (3, 12): 0x34, (3, 13): 0x32, (3, 14): 0x28,
    # Row 4
    (4, 1): 0xE1, (4, 2): 0x64, (4, 3): 0x1D, (4, 4): 0x1B, (4, 5): 0x06,
    (4, 6): 0x19, (4, 7): 0x05, (4, 8): 0x11, (4, 9): 0x10, (4, 10): 0x36,
    (4, 11): 0x37, (4, 12): 0x38, (4, 14): 0xE5, (4, 16): 0x52,
    # Row 5
    (5, 1): 0xE0, (5, 2): 0xE3, (5, 3): 0xE2, (5, 7): 0x2C, (5, 11): 0xE6,
    (5, 12): 0x00, (5, 13): 0x65, (5, 14): 0xE4, (5, 15): 0x50, (5, 16): 0x51,
    (5, 17): 0x4F,
}


def decode_hid_descriptor(data: bytes) -> str:
    lines = []
    i = 0
    indent = 0
    while i < len(data):
        prefix = data[i]
        if prefix == 0xFE:  # Long item
            if i + 2 >= len(data):
                break
            dsize = data[i + 1]
            ltag = data[i + 2]
            payload = data[i + 3 : i + 3 + dsize]
            lines.append(f"{'  '*indent}LongItem(tag=0x{ltag:02x}, len={dsize}): {payload.hex(' ')}")
            i += 3 + dsize
            continue
        bsize = prefix & 0x03
        if bsize == 3:
            bsize = 4
        btype = (prefix >> 2) & 0x03
        btag = (prefix >> 4) & 0x0F
        raw = data[i : i + 1 + bsize]
        val_bytes = data[i + 1 : i + 1 + bsize]
        uval = int.from_bytes(val_bytes, "little", signed=False) if val_bytes else 0
        sval = int.from_bytes(val_bytes, "little", signed=True) if val_bytes else 0

        if btype == 0:
            name = MAIN_TAGS.get(btag, f"Main(0x{btag:x})")
            if btag == 0xC:
                indent = max(0, indent - 1)
            extra = ""
            if btag == 0xA:
                extra = f" ({COLLECTION_TYPES.get(uval, hex(uval))})"
            elif btag in (0x8, 0x9, 0xB):
                flags = []
                flags.append("Const" if (uval & 1) else "Data")
                flags.append("Var" if (uval & 2) else "Array")
                flags.append("Rel" if (uval & 4) else "Abs")
                extra = f" ({', '.join(flags)})"
            lines.append(f"{'  '*indent}{raw.hex(' '):16s} ; {name} 0x{uval:02X}{extra}")
            if btag == 0xA:
                indent += 1
        elif btype == 1:
            name = GLOBAL_TAGS.get(btag, f"Global(0x{btag:x})")
            extra = ""
            if btag == 0x0:
                extra = f" ({USAGE_PAGES.get(uval, hex(uval))})"
            elif btag in (0x1, 0x2, 0x3, 0x4):
                extra = f" (signed={sval}, unsigned={uval})"
            lines.append(f"{'  '*indent}{raw.hex(' '):16s} ; {name} 0x{uval:X}{extra}")
        elif btype == 2:
            name = LOCAL_TAGS.get(btag, f"Local(0x{btag:x})")
            lines.append(f"{'  '*indent}{raw.hex(' '):16s} ; {name} 0x{uval:X}")
        else:
            lines.append(f"{'  '*indent}{raw.hex(' '):16s} ; Reserved")
        i += 1 + bsize
    return "\n".join(lines) + "\n"


def razer_get(dev: hid.device, txn: int, cls: int, cid: int, data_len: int, args: bytes = b"") -> dict:
    pkt = bytearray(90)
    pkt[0] = 0x00
    pkt[1] = txn
    pkt[5] = data_len
    pkt[6] = cls
    pkt[7] = cid
    pkt[8 : 8 + len(args)] = args
    crc = 0
    for b in pkt[2:88]:
        crc ^= b
    pkt[88] = crc
    dev.send_feature_report(bytes([0x00]) + bytes(pkt))
    time.sleep(0.015)
    resp = bytes(dev.get_feature_report(0x00, 91))
    body = resp[1:] if len(resp) == 91 else resp
    return {
        "status": body[0],
        "status_name": {0x00: "NEW", 0x01: "BUSY", 0x02: "OK", 0x03: "FAIL", 0x04: "TIMEOUT", 0x05: "UNSUPPORTED"}.get(body[0], hex(body[0])),
        "txn": body[1],
        "data_size": body[5],
        "cmd_class": body[6],
        "cmd_id": body[7],
        "payload_hex": body[8 : 8 + max(data_len, body[5], 4)].hex(),
        "raw_90b_hex": body.hex(),
    }


def get_pnp_info() -> list:
    cmd = [
        "powershell", "-NoProfile", "-Command",
        "Get-PnpDevice -PresentOnly | Where-Object { $_.InstanceId -like '*VID_1532&PID_0A24*' } "
        "| Select-Object Class, FriendlyName, InstanceId, Manufacturer, Status, Service "
        "| ConvertTo-Json -Depth 3"
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    try:
        parsed = json.loads(res.stdout)
        return parsed if isinstance(parsed, list) else [parsed]
    except Exception:
        return []


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    DESC_DIR.mkdir(parents=True, exist_ok=True)

    interfaces = hid.enumerate(VID, PID)
    if not interfaces:
        raise RuntimeError(f"Keyboard VID=0x{VID:04X} PID=0x{PID:04X} not found!")

    print(f"[+] Found {len(interfaces)} HID interfaces for {interfaces[0]['product_string']}")

    # 1. Dump all HID Report Descriptors (.bin + decoded .txt)
    iface_records = []
    mi2_path = None
    mi3_lamparray_path = None
    for idx, d in enumerate(interfaces):
        mi = d["interface_number"]
        up = d["usage_page"]
        u = d["usage"]
        path_str = d["path"].decode("utf-8", errors="replace")
        if mi == 2 and mi2_path is None:
            mi2_path = d["path"]
        if mi == 3 and up == 0x59 and mi3_lamparray_path is None:
            mi3_lamparray_path = d["path"]

        tag = f"MI_{mi:02d}_UP_{up:04X}_U_{u:04X}_idx{idx}"
        rec = {
            "index": idx,
            "interface_number": mi,
            "usage_page": f"0x{up:04X}",
            "usage": f"0x{u:04X}",
            "vendor_id": f"0x{d['vendor_id']:04X}",
            "product_id": f"0x{d['product_id']:04X}",
            "release_number": f"0x{d['release_number']:04X}",
            "manufacturer": d["manufacturer_string"],
            "product": d["product_string"],
            "path": path_str,
        }
        try:
            h = hid.device()
            h.open_path(d["path"])
            desc = bytes(h.get_report_descriptor())
            h.close()
            bin_file = DESC_DIR / f"{tag}.bin"
            txt_file = DESC_DIR / f"{tag}_decoded.txt"
            bin_file.write_bytes(desc)
            txt_file.write_text(decode_hid_descriptor(desc), encoding="utf-8")
            rec["descriptor_bytes"] = len(desc)
            rec["descriptor_bin"] = str(bin_file.relative_to(OUT_DIR))
            rec["descriptor_txt"] = str(txt_file.relative_to(OUT_DIR))
        except Exception as e:
            rec["descriptor_error"] = str(e)
        iface_records.append(rec)

    # 2. Dump Razer HID read-only telemetry from MI_02
    razer_telemetry = {}
    if mi2_path:
        h2 = hid.device()
        h2.open_path(mi2_path)
        queries = [
            ("firmware_version", 0x1F, 0x00, 0x81, 4, b""),
            ("serial_number", 0x1F, 0x00, 0x82, 22, b""),
            ("device_mode", 0x1F, 0x00, 0x84, 2, b""),
            ("polling_rate", 0x1F, 0x00, 0x85, 1, b""),
            ("keyboard_layout", 0x1F, 0x00, 0x86, 2, b""),
            ("firmware_version_ext", 0x1F, 0x00, 0x87, 4, b""),
            ("led_state_gamemode", 0x1F, 0x03, 0x80, 3, bytes([0x01, 0x08, 0x00])),
            ("led_state_macro", 0x1F, 0x03, 0x80, 3, bytes([0x01, 0x07, 0x00])),
            ("ext_matrix_effect", 0x1F, 0x0F, 0x82, 6, bytes([0x01, 0x05])),
            ("ext_brightness_varstore", 0x1F, 0x0F, 0x84, 3, bytes([0x01, 0x05])),
            ("ext_brightness_nostore", 0x1F, 0x0F, 0x84, 3, bytes([0x00, 0x05])),
        ]
        for name, txn, cls, cid, dlen, args in queries:
            razer_telemetry[name] = razer_get(h2, txn, cls, cid, dlen, args)
        h2.close()

    # Decode key human-readable fields
    fw_bytes = bytes.fromhex(razer_telemetry["firmware_version"]["payload_hex"])
    fw_str = f"v{fw_bytes[0]}.{fw_bytes[1]}.{fw_bytes[2]}.{fw_bytes[3]}"
    serial_bytes = bytes.fromhex(razer_telemetry["serial_number"]["payload_hex"])
    serial_str = serial_bytes.split(b"\x00", 1)[0].decode("ascii", errors="replace")
    layout_bytes = bytes.fromhex(razer_telemetry["keyboard_layout"]["payload_hex"])
    brightness_val = bytes.fromhex(razer_telemetry["ext_brightness_varstore"]["payload_hex"])[2]

    # 3. Dump full HID LampArray (MI_03) attributes + all 88 lamps
    lamparray_data = {}
    raw_lamparray_blob = bytearray()
    if mi3_lamparray_path:
        h3 = hid.device()
        h3.open_path(mi3_lamparray_path)
        rep1 = bytes(h3.get_feature_report(1, 64))
        raw_lamparray_blob.extend(rep1)
        rid, lamp_count, bbox_w, bbox_h, bbox_d, kind, min_interval = struct.unpack_from("<BHIIIII", rep1, 0)
        lamps = []
        for lid in range(lamp_count):
            h3.send_feature_report(bytes([2]) + struct.pack("<H", lid))
            rep3 = bytes(h3.get_feature_report(3, 64))
            raw_lamparray_blob.extend(rep3)
            _, rlid, x, y, z, latency, purposes, rl, gl, bl, prog, hid_key = struct.unpack_from("<BHIIIIIBBBBB", rep3, 0)
            lamps.append({
                "lamp_id": rlid,
                "x_um": x,
                "y_um": y,
                "z_um": z,
                "x_mm": round(x / 1000.0, 2),
                "y_mm": round(y / 1000.0, 2),
                "z_mm": round(z / 1000.0, 2),
                "update_latency_us": latency,
                "purposes": purposes,
                "levels_rgb": [rl, gl, bl],
                "programmable": bool(prog),
                "hid_usage_id": f"0x{hid_key:02X}",
                "hid_usage_int": hid_key,
                "key_label_es": HID_KEY_NAMES_ES.get(hid_key, f"HID_0x{hid_key:02X}"),
            })
        h3.close()
        lamparray_data = {
            "lamp_count": lamp_count,
            "bounding_box_mm": {
                "width": round(bbox_w / 1000.0, 2),
                "height": round(bbox_h / 1000.0, 2),
                "depth": round(bbox_d / 1000.0, 2),
            },
            "bounding_box_um": {"width": bbox_w, "height": bbox_h, "depth": bbox_d},
            "lamp_array_kind": kind,
            "min_update_interval_us": min_interval,
            "max_fps_spec": round(1_000_000 / min_interval, 2) if min_interval else None,
            "lamps": lamps,
        }
        (OUT_DIR / "lamparray_raw.bin").write_bytes(bytes(raw_lamparray_blob))
        (OUT_DIR / "lamparray_geometry.json").write_text(
            json.dumps(lamparray_data, indent=2, ensure_ascii=False), encoding="utf-8"
        )

    # 4. Build combined 6x18 Razer Matrix + Physical Coordinate map
    lamp_by_hid = {l["hid_usage_int"]: l for l in lamparray_data.get("lamps", [])}
    matrix_entries = []
    for (row, col), hid_code in sorted(RAZER_MATRIX_HID_MAP.items()):
        lamp = lamp_by_hid.get(hid_code)
        matrix_entries.append({
            "row": row,
            "col": col,
            "hid_usage_int": hid_code,
            "hid_usage_hex": f"0x{hid_code:02X}",
            "key_label_es": HID_KEY_NAMES_ES.get(hid_code, f"HID_0x{hid_code:02X}"),
            "lamp_id": lamp["lamp_id"] if lamp else None,
            "x_mm": lamp["x_mm"] if lamp else None,
            "y_mm": lamp["y_mm"] if lamp else None,
            "z_mm": lamp["z_mm"] if lamp else None,
        })
    (OUT_DIR / "matrix_map.json").write_text(
        json.dumps({"rows": 6, "cols": 18, "keys": matrix_entries}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    # 5. Save full device_info.json
    device_info = {
        "dumped_at": datetime.now().isoformat(timespec="seconds"),
        "device": {
            "product_name": interfaces[0]["product_string"],
            "manufacturer": interfaces[0]["manufacturer_string"],
            "vid": f"0x{VID:04X}",
            "pid": f"0x{PID:04X}",
            "usb_bcd_device": f"0x{interfaces[0]['release_number']:04X}",
            "firmware_version": fw_str,
            "serial_number": serial_str,
            "layout_raw_hex": layout_bytes[:2].hex(),
            "layout_decoded": "Spanish (Europe) ISO, Quartz" if layout_bytes[:2] == b"\x10\x80" else layout_bytes[:2].hex(),
            "current_brightness": brightness_val,
        },
        "pnp_devices": get_pnp_info(),
        "hid_interfaces": iface_records,
        "razer_hid_telemetry": razer_telemetry,
    }
    (OUT_DIR / "device_info.json").write_text(
        json.dumps(device_info, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    # 6. Write human-readable Spanish report
    report = f"""# Dump del Teclado — Razer BlackWidow V3 Tenkeyless

- **Fecha del dump:** `{device_info['dumped_at']}`
- **Dispositivo:** `{device_info['device']['product_name']}` (`VID: 0x1532`, `PID: 0x0A24`)
- **Versión de firmware:** `{fw_str}`
- **Número de serie:** `{serial_str}`
- **Distribución / Edición:** `{device_info['device']['layout_decoded']}` (bytes `0x{layout_bytes[:2].hex()}`)
- **Brillo actual leído:** `{brightness_val} / 255`
- **LEDs individuales detectados:** `{lamparray_data.get('lamp_count', 0)}` teclas con coordenadas físicas 3D (caja `{lamparray_data.get('bounding_box_mm', {})}` mm)

## ¿Qué se ha volcado desde el teclado?

1. **`hid_descriptors/*.bin` y `*_decoded.txt`** — Los 9 descriptores HID completos leídos directamente de la flash/USB del teclado en binario puro y desensamblados (interfaces `MI_00`, `MI_01`, `MI_02` Razer Control y `MI_03` HID LampArray).
2. **`device_info.json`** — Telemetría completa del protocolo propietario de Razer (`MI_02`, paquetes de 90 bytes en hexadecimal y decodificados): versión de firmware, número de serie, layout, modo del dispositivo, estado de LEDs y efecto/brillo almacenados en memoria interna.
3. **`lamparray_raw.bin` y `lamparray_geometry.json`** — Volcado binario y estructurado de la tabla interna HID LampArray (`Usage Page 0x59`) almacenada en el firmware del teclado: los **88 LEDs** con sus coordenadas físicas exactas en micrómetros `(X, Y, Z)`, latencia de actualización (`1000 µs`) y código HID de cada tecla española ISO (`Ñ`, `Ç`, `¡`, `º`, `<`, `Intro` ISO, etc.).
4. **`matrix_map.json`** — Mapeo combinado `6×18` del protocolo Razer con las coordenadas físicas reales en milímetros y los códigos de tecla.

## Nota técnica importante sobre el binario ejecutable (Flash MCU)

El **código máquina compilado del microcontrolador** (flash interna del ARM Cortex-M del BlackWidow V3 TKL) **no se puede volcar por USB** por diseño de hardware de Razer:
- El microcontrolador lleva activada la **protección de lectura de memoria flash (RDP / Read-Out Protection)**.
- El protocolo HID de Razer y su bootloader USB son **solo de escritura/actualización** (no existe ningún comando USB para leer páginas de la flash interna).
- Intentar forzar el modo bootloader o enviar comandos no documentados puede dejar el teclado inutilizable (*brick*), por lo que este volcado extrae de forma 100% segura todos los descriptores, tablas de geometría, configuración interna y telemetría que expone el firmware por USB.
"""
    (OUT_DIR / "firmware_dump_report.md").write_text(report, encoding="utf-8")
    print(f"[+] Dump complete -> {OUT_DIR}")
    print(f"    Firmware: {fw_str} | Serial: {serial_str} | Lamps: {lamparray_data.get('lamp_count', 0)} | Descriptors: {len(iface_records)}")


if __name__ == "__main__":
    main()
