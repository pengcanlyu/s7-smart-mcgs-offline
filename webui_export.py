"""Read-only McgsPro to WebUI migration evidence. Never edit a live project."""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from dataclasses import replace
from hashlib import sha256
import io
import json
import math
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import native_tool as nt
from mcs_window_archive import Reader, WindowArchive
from mcs_input_text import InputRecord, LabelRecord
from mcs_button_control import ButtonArchive
from mcs_plugin_controls import PluginControl
from 原生界面样式 import CommonEnvelope, GroupArchive, MultiButtonTail, MultiState
from 窗口事件归档 import 窗口事件


def check(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return sha256(data).hexdigest()


def clean(obj):
    if isinstance(obj, bytes):
        return {"bytes": len(obj), "sha256": digest(obj)}
    if isinstance(obj, dict):
        return {k: clean(v) for k, v in obj.items()}
    if isinstance(obj, (tuple, list)):
        return [clean(v) for v in obj]
    if isinstance(obj, float) and not math.isfinite(obj):
        return str(obj)
    return obj


def save(path, obj):
    path.write_text(json.dumps(clean(obj), ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")


def table(path, headers, rows):
    with path.open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(headers)
        for row in rows:
            # This is a review sheet, not a vendor import file. JSON is authoritative.
            writer.writerow(["'" + v if isinstance(v, str) and v.lstrip().startswith(
                ("=", "+", "-", "@")) else v for v in row])


def color(value):
    return "#" + struct.pack("<I", value)[:3].hex().upper()


def smart_channels(data, catalog):
    """Smart200 7.001: pair MFC link records and the driver's independent address table."""
    anchor = "设备0_通讯状态".encode("utf-16le")
    check(data.count(anchor) == 1 and "西门子_Smart200".encode("utf-16le") in data[:512],
          "Not a recognized single Smart200 child device")
    reader = Reader(data, data.index(anchor) + len(anchor))
    reader.take(25)
    count = reader.u32()
    check(0 < count <= 50000, "Invalid channel count")
    links = []
    for i in range(count):
        name, var, aux1, aux2 = [reader.cstring()[0] for _ in range(4)]
        oid, kind, offset, freq, flag = struct.unpack("<iiiiB", reader.take(17))
        check(not aux1 and not aux2 and offset == -1 and flag in (0, 1), f"Unknown link {i}")
        scale = None
        if flag:
            check(reader.u16() == 1, "Unknown channel processor list")
            tag = reader.u16()
            if tag == 65535:
                check(reader.take(22) == b"\0\0\x12\0CDevDealMethodGCZH", "Processor type")
            else:
                check(tag == 0x8005, "Processor reference")
            vals = struct.unpack("<10f", reader.take(40))
            check(all(math.isfinite(x) for x in vals) and not any(vals[1::2])
                  and not vals[8] and reader.cstring()[0] == "#通道处理:(5)|", "Scale layout")
            scale = dict(raw=[vals[0], vals[2]], engineering=[vals[4], vals[6]])
        check((var and catalog.get(var) == (oid, kind)) or (not var and oid == -1),
              f"Device and object catalog disagree at {i}")
        links.append(dict(index=i, channel=name, variable=var, variable_id=oid if var else None,
                          object_type=kind, frequency=freq, scale=scale))

    driver = Reader(reader.take(reader.u32()))
    driver.take(38)
    check(driver.u32() == count, "Driver and link channel counts differ")
    for link in links:
        mode, area, db, addr, bit, dtype, aux1, aux2, size = struct.unpack("<9i", driver.take(36))
        check(0 < size < 256 and not (aux1 or aux2) and 0 <= area <= 3 and db == int(area == 3),
              "Unsupported Smart200 address layout")
        check(driver.take(size).decode("gbk") == link["channel"], "Driver name mismatch")
        check(mode in (0, 2) and addr >= 0, "Unsupported direction or offset")
        tail, typ = "", None
        if 0 <= dtype <= 7 and dtype == bit:
            tail, typ = "." + str(bit), "bit"
            prefix = ""
        else:
            check(bit == 0 and dtype in (80, 83, 84, 86), "Unsupported register format")
            prefix, typ = {80: ("B", "uint8"), 83: ("W", "uint16"), 84: ("W", "int16"),
                           86: ("D", "uint32")}[dtype]
        area_name = "IQMV"[area]
        direction = "读写" if mode == 2 else "只读"
        channel_type = {80: "BUB", 83: "WUB", 84: "WB", 86: "DUB"}.get(dtype, "")
        match = re.fullmatch(re.escape(direction + area_name + channel_type) + r"(\d+)" +
                             re.escape(tail), link["channel"])
        check(match and int(match[1]) == addr, "Channel label differs from driver address")
        link.update(address=f"{area_name}{prefix}{addr}{tail}", storage=typ, direction=direction)
    check(driver.pos == len(driver.data), "Unexpected driver trailer")
    return links


def legacy_read_view(record):
    """In a disposable read view, decode 0x10 BMP as the same length-delimited layout as 2."""
    if record.type_id not in (0x5025, 0x5027, 0x502A, 0x5028):
        return record, []
    out = bytearray(record.payload)
    positions = []
    for hit in re.finditer(b"BM", record.payload):
        start = hit.start() - 16
        if start < 0:
            continue
        mode, width, height, n = struct.unpack_from("<4I", record.payload, start)
        if mode != 16:
            continue
        blob = record.payload[hit.start():hit.start() + n]
        if len(blob) < 54 or len(blob) != n or struct.unpack_from("<I", blob, 2)[0] != n:
            continue
        check(struct.unpack_from("<2I", blob, 18) == (width, height), "BMP dimensions")
        with Image.open(io.BytesIO(blob)) as im:
            check(im.format == "BMP" and im.size == (width, height), "Invalid image")
            im.load()
        positions.append(start)
        out[start] = 2
    return (replace(record, payload=bytes(out)) if positions else record), positions


def image_asset(data, assets):
    if not data:
        return None
    r = Reader(data)
    mode = r.u32()
    if mode == 0x80:
        return {"library_reference": r.cstring()[0]}
    if mode not in (2, 16):
        return {"mode": mode, "unresolved": True}
    width, height, n = r.u32(), r.u32(), r.u32()
    raw = r.take(n)
    check(r.pos == len(data), "Unsupported embedded image envelope")
    ext = "jpg" if raw.startswith(b"\xff\xd8\xff") else "bmp" if raw.startswith(b"BM") else (
        "png" if raw.startswith(b"\x89PNG\r\n\x1a\n") else None)
    result = dict(width=width, height=height, payload_sha256=digest(raw))
    if raw.startswith(b"VS") and raw[14:].startswith(b"<?xml"):
        check(len(raw) == int.from_bytes(raw[2:6], "little")
              and len(raw) - 14 == int.from_bytes(raw[12:14], "little")
              and raw.rstrip().endswith(b"</svg>"), "Unknown VS picture layout")
        # Retain as inert text, not an executable browser document.
        path = assets / (digest(raw)[:24] + ".svg.txt")
        path.write_bytes(raw[14:])
        return dict(result, file="assets/" + path.name, xml_sha256=digest(raw[14:]))
    if not ext:
        return dict(result, unresolved=True)
    # Some projects include bytes after JPEG EOI. Keep the embedded payload intact.
    with Image.open(io.BytesIO(raw)) as im:
        im.load()
        result["image_size"] = list(im.size)
    filename = digest(raw)[:24] + "." + ext
    path = assets / filename
    if not path.exists():
        path.write_bytes(raw)
    check(path.read_bytes() == raw, "Embedded asset changed")
    return dict(result, file="assets/" + filename)


def font(raw):
    reader = Reader(raw)
    reader.u8()
    count = reader.u32()
    out = []
    for _ in range(count):
        language, height = reader.u32(), reader.unpack("<i")
        props = reader.take(24)
        out.append(dict(language=language, height=height, face=reader.cstring()[0],
                        weight=struct.unpack_from("<i", props, 8)[0]))
    check(reader.pos == len(raw), "Font trailer")
    return out


def slots(flags, texts, ids):
    return [dict(index=i, flags=value, text=t.value, raw_id=key)
            for i, (value, t, key) in enumerate(zip(flags.items, texts.items, ids.items, strict=True))
            if value or t.value]


def detail_multistate(record, item, assets, bind, review):
    q = MultiState.parse(record)
    check(q.to_record().payload == record.payload, "State payload differs after parsing")
    states = []
    for level, fill, layers, labels in zip(q.levels, q.fills, q.images, q.texts, strict=True):
        states.append(dict(level=level, brush=fill[0], fill=color(fill[1]),
                           images=[image_asset(x.picture, assets) for x in layers],
                           text=[dict(caption=x.caption.value, ink=color(int.from_bytes(x.tail[:4], "little")),
                                      font=font(x.font)) for x in labels]))
    item["states"] = states
    if record.type_id == 0x502A:
        r = Reader(q.tail)
        check(r.u32() == 0, "Unsupported display expression prefix")
        expr = r.cstring()[0]
        fields = struct.unpack("<4I", r.take(16))
        extra, suffix = r.cstring()[0], r.u32()
        check(r.pos == len(r.data), "Unsupported display expression tail")
        item["display_flags"] = [*fields, suffix]
        bind("display", expr)
        if extra:
            bind("secondary_expression", extra)
        return
    t = MultiButtonTail.parse(q.tail)
    check(t.to_bytes() == q.tail, "Button expression tail")
    for role, expr, words in (("input_slot", t.input_expression.value, t.input_words),
                              ("output_slot", t.output_expression.value, t.output_words)):
        if expr:
            bind(role, expr, words[0])
        else:
            review("empty_" + role)
    if t.input_expression.value != t.output_expression.value:
        review("button_slots_differ")
    # These are candidates from the five-mode layout, not authorization to implement live writes.
    r = Reader(t.rest)
    params = struct.unpack("<10I", r.take(40))
    aux = r.cstring()[0]
    item["action_words"] = list(params)
    item["action_aux"] = aux
    if aux:
        bind("action_aux", aux)
    if params[3:5] == (0x3f800000, 0x42c80000) and params[2] < 5:
        item["action_candidate"] = ["set_one", "set_zero", "toggle",
                                    "press_one_release_zero", "press_zero_release_one"][params[2]]
    else:
        review("button_mode_unrecognized")
    item["requires_interaction_check"] = True


def control_details(record, cm, item, assets, bind, review):
    kind = record.type_id
    projected = cm.project_without_animations()
    if kind in (0x502A, 0x5028):
        detail_multistate(record, item, assets, bind, review)
    elif kind == 0x5009:
        item["image"] = image_asset(cm.content, assets)
    elif kind == 0x5025:
        q = InputRecord.parse(projected)
        item.update(unit=q.unit, minimum=q.limit("minimum"), maximum=q.limit("maximum"),
                    enabled_expression=q.enabled_expression, disable_when_nonzero=q.disabled_when_nonzero,
                    input_properties=q.properties, keyboard_window=q.keyboard_window,
                    font=font(q.font), fill=color(q.properties[1]), ink=color(q.properties[0]))
        bind("value", q.variable, q.variable_id)
        if q.enabled_expression:
            bind("enabled_condition", q.enabled_expression)
        for key in ("minimum", "maximum"):
            if isinstance(item[key], str):
                bind(key, item[key])
    elif kind == 0x5008:
        q = LabelRecord.parse(projected)
        item.update(caption=q.caption, font=font(q.font), ink=color(q.colour), unit=q.unit)
    elif kind == 0x5027:
        q = ButtonArchive.parse(projected)
        meta = q.metadata.properties
        item.update(q.summary())
        item.update(press_slots=slots(meta.flags_down, meta.texts_down, meta.ids_down),
                    release_slots=slots(meta.flags_up, meta.texts_up, meta.ids_up),
                    legacy_slots=slots(q.action_modes, q.action_texts, q.action_ids),
                    safety_mode=q.safety_mode, hold_time_raw=q.hold_time,
                    confirmation_time_raw=q.confirmation_time,
                    control_states=[dict(caption=meta.caption.value, font=font(meta.font),
                                         ink=color(meta.words[5]), fill=color(meta.words[6]),
                                         image=image_asset(meta.picture, assets)),
                                    dict(caption=q.caption.value, font=font(q.font),
                                         ink=color(q.caption_words[1]), fill=color(meta.words[1]),
                                         image=image_asset(q.picture, assets))],
                    requires_interaction_check=True)
        if q.enabled_expression.value:
            bind("enabled_condition", q.enabled_expression.value)
        for key in ("press_slots", "release_slots", "legacy_slots"):
            for action in item[key]:
                if action["text"]:
                    bind(key, action["text"], action["raw_id"])
    elif kind == 0x5031:
        # Legacy gauges encode a value name, separator, and two hex-packed CString bounds.
        candidates = []
        for hit in re.finditer(b"\xff\xfe\xff", cm.content):
            try:
                field = Reader(cm.content, hit.start()).cstring()[0]
                name, sep, data = field.partition("\x01")
                if not sep or not name or not re.fullmatch("[0-9a-fA-F]+", data):
                    continue
                reader = Reader(bytes.fromhex(data))
                candidates.append((name, reader.cstring()[0], reader.cstring()[0]))
            except (ValueError, UnicodeError, struct.error):
                continue
        check(len(candidates) == 1, "No unique legacy gauge binding")
        name, lower, upper = candidates[0]
        item["gauge"] = dict(value=name, lower=lower, upper=upper)
        bind("gauge_value", name)
        for role, v in (("gauge_lower", lower), ("gauge_upper", upper)):
            if not re.fullmatch(r"-?\d+(?:\.\d+)?", v):
                bind(role, v)
                cylinder = r"^[上下左右前后]缸"
                if re.match(cylinder, name) and re.match(cylinder, v) and name[0] != v[0]:
                    review("cross_cylinder_" + role)
    elif kind == 0x503D:
        plugin = PluginControl.parse(projected)
        item["plugin"] = plugin.path
        if "alarmtableview" not in plugin.path.lower():
            review("special_control_review")
            return
        reader = Reader(plugin.core)
        reader.take(36)
        group = reader.take(reader.u32()).decode("utf-8")
        check(reader.take(20) == bytes(12) + b"\xff"*8, "Unknown alarm table group field")
        bind("alarm_group", group, reader.u32())


def export_page(page, page_name, archive, out, variables, windows, review_list, totals):
    controls = []
    settings = archive.settings()
    check(settings.field("name").value == page_name, "Window identity mismatch")
    events = 窗口事件.解析(settings.event_tail)
    result = dict(id=page, name=page_name, width=settings.field("width").value,
                  height=settings.field("height").value, background=color(settings.field("background").value),
                  events=dict(open=events.打开, cycle=events.循环, period_ms=events.周期毫秒, close=events.退出),
                  controls=controls)

    def visit(c, path, parent):
        item = dict(path=path, type=f"0x{c.type_id:04X}", payload_sha256=digest(c.payload),
                    bindings=[], review=[])
        totals[item["type"]] += 1
        controls.append(item)

        def review(reason):
            if reason not in item["review"]:
                item["review"].append(reason)
                review_list.append(dict(page=page, path=path, reason=reason))

        def bind(role, expr, expected=None):
            if not expr:
                review("missing_" + role)
                return
            row = dict(role=role, expression=expr)
            item["bindings"].append(row)
            if expr in windows and role.endswith("_slots"):
                row.update(status="page_reference", page=windows[expr])
                return
            if expr not in variables:
                if expr.startswith("$"):
                    row["status"] = "system_expression"
                elif expr in ("0", "1"):
                    row["status"] = "literal"
                else:
                    row["status"] = "expression_review"
                    review("unresolved_" + role)
                return
            var = variables[expr]
            row.update(variable_id=var["id"], channels=var["channel_indexes"])
            if role == "display" and not row["channels"]:
                review("display_no_device_link")
            if expected not in (None, -1, 0xffffffff) and expected != var["id"]:
                row.update(status="id_mismatch", stored_id=expected)
                review("id_mismatch")
            elif len(row["channels"]) > 1:
                row["status"] = "multiple_channels"
                review("multiple_channels")
            else:
                row["status"] = "device" if row["channels"] else "catalog_only"

        try:
            raw_cm = CommonEnvelope.parse(c)
            check(raw_cm.to_record().payload == c.payload, "Common fields failed roundtrip")
            x, y, right, bottom = raw_cm.rect
            rect = [x, y, right, bottom]
            if parent:
                px, py, pr, pb = parent
                rect = [round(px + x*(pr-px)/10000), round(py + y*(pb-py)/10000),
                        round(px + right*(pr-px)/10000), round(py + bottom*(pb-py)/10000)]
            item.update(name=raw_cm.name.value, rect_native=list(raw_cm.rect), rect_px=rect,
                        animations=raw_cm.animations,
                        brush_color=color(struct.unpack_from("<I", raw_cm.prefix, raw_cm.brush_offset+6)[0]),
                        pen_color=color(struct.unpack_from("<I", raw_cm.prefix, raw_cm.pen_offset+14)[0]))
            for anim in raw_cm.animations:
                if anim.get("expression"):
                    bind(anim["class_name"], anim["expression"])
                if anim["class_name"] == "CAniClick":
                    item["requires_interaction_check"] = True
                    for text in anim.get("action_texts", []):
                        if text:
                            bind("click_slots", text)
                for j, body in enumerate(anim.get("tail_arrays", [])):
                    if isinstance(body, bytes) and body:
                        review(f"animation_payload_{j}")
            if c.type_id == 0x503A:
                for j, child in enumerate(GroupArchive.parse(c).children):
                    visit(child, path + [j], rect)
            else:
                view, offsets = legacy_read_view(c)
                if offsets:
                    totals["legacy_bmp_controls"] += 1
                    item["legacy_bmp_count"] = len(offsets)
                cm = CommonEnvelope.parse(view) if offsets else raw_cm
                control_details(view, cm, item, out / "assets", bind, review)
                if c.type_id in (0x5031, 0x503D) and not item["bindings"]:
                    review("special_control_review")
                if c.type_id in (0x502A, 0x5028, 0x5025, 0x5027):
                    totals["decoded_" + item["type"]] += 1
        except (ValueError, UnicodeError, struct.error, IndexError, OSError) as error:
            item["parse_error"] = str(error)
            totals["parse_errors"] += 1
            review("decode_failed")
    for j, c in enumerate(archive.controls):
        visit(c, [j], None)
    save(out / "pages" / f"{page}.json", result)
    return result


def get_variables(export):
    module = nt.pro_format()
    raw = nt.unwrapped(export.blob("System", "ObjData", "lbContext"))
    values = module.variables(raw)
    check(module.pack_variables(values) == raw, "Object table failed roundtrip")
    result = {v["name"]: dict(id=v["id"], kind=v["kind"], note=v["note"], unit=v["unit"],
                              channel_indexes=[]) for v in values}
    check(len(result) == len(values), "Duplicate variable names")
    index = {v["id"]: v["name"] for v in values}
    check(len(index) == len(values), "Duplicate variable IDs")
    # ObjData 12.0 stores a vector of numeric member IDs, not member names.
    for v in values:
        if v["kind"] == 0xffffffff:
            ext = v["extension"]
            count = int.from_bytes(ext[:4], "little")
            if struct.unpack("<f", values.document_header)[0] == 12.0 and len(ext) == count*4 + 16:
                refs = struct.unpack_from(f"<{count}I", ext, 4)
                result[v["name"]]["members"] = [index[k] for k in refs]
    return result


def strategies(export):
    nodes, registry, _, _ = export.strategy_pair()
    out = []
    for node in nodes:
        programs = []
        for i, row in enumerate(node.fields.get("rows", [])):
            for j, cell in enumerate(row.fields.get("cells", []) if row else []):
                for k, action in enumerate(cell.fields.get("actions", []) if cell else []):
                    if action and action.class_name == "CStgyFuncProg":
                        programs.append(dict(path=[i, j, k], source=action.fields["source"]))
        out.append(dict(name=node.fields["name"], programs=programs))
    return dict(trigger_count=len(registry.triggers), strategies=out)


def run(export, out):
    check(export.index.get("project_family") == "Pro", "Only McgsPro MCP is supported")
    variables = get_variables(export)
    catalog = {name: (v["id"], v["kind"]) for name, v in variables.items()}
    device_keys = [key for t, key in export.rows if t == "WndDevice"]
    check(len(device_keys) == 1, "Expected one device window")
    device = nt.unwrapped(export.blob("WndDevice", device_keys[0], "lbObjects"))
    links = smart_channels(device, catalog)
    for link in links:
        if link["variable"]:
            variables[link["variable"]]["channel_indexes"].append(link["index"])
    save(out / "channels.json", links)
    save(out / "variables.json", variables)
    save(out / "strategies.json", strategies(export))
    windows = {r["strName"]: int(key) for (t, key), r in export.rows.items()
               if t == "WndUser" and not r.get("iDeleteFlag")}
    pages, review, counts, controls, bindings = [], [], Counter(), [], []
    (out / "pages").mkdir()
    (out / "assets").mkdir()
    for name, key in sorted(windows.items(), key=lambda pair: pair[1]):
        raw = nt.unwrapped(export.blob("WndUser", str(key), "lbObjects"))
        page = nt.WindowArchive.parse(raw)
        check(page.to_bytes() == raw, "Window roundtrip failed: " + str(key))
        result = export_page(key, name, page, out, variables, windows, review, counts)
        pages.append(dict(id=key, name=name, file=f"pages/{key}.json", sha256=digest(raw),
                          top_level=len(page.controls), with_children=len(result["controls"])))
        for item in result["controls"]:
            ident = [key, name, ".".join(map(str, item["path"])), item.get("name", ""), item["type"]]
            labels = [f"{s['level']:g}:" + " ".join(v["caption"] for v in s["text"])
                      for s in item.get("states", [])]
            controls.append(ident + [str(item.get("rect_px", [])), item.get("caption", ""),
                                      " | ".join(labels), item.get("action_candidate", ""),
                                      " | ".join(item["review"])])
            for b in item["bindings"]:
                indices = b.get("channels", [])
                bindings.append(ident + [b["role"], b["expression"], b.get("variable_id", ""),
                                          b["status"], " | ".join(links[i]["channel"] for i in indices)])
                counts["bindings_" + b["status"]] += 1
    prefix = ["窗口ID", "窗口", "层级路径", "控件", "类型"]
    table(out / "controls.csv", prefix + ["像素范围", "标题", "状态文案", "候选动作", "待核"], controls)
    table(out / "bindings.csv", prefix + ["用途", "表达式", "变量ID", "核对状态", "原通道"], bindings)
    save(out / "review.json", review)
    manifest = dict(schema="mcgs-webui/1", source_sha256=export.index["sha256"],
                    project_version=export.index["project_version"], pages=pages,
                    controls=len(controls), binding_slots=len(bindings), channel_count=len(links),
                    variable_count=len(variables), counts=dict(counts), review_entries=len(review),
                    native_runtime_verified=False, plc_verified=False, interaction_modes_verified=False)
    save(out / "manifest.json", manifest)
    print(json.dumps({k: v for k, v in manifest.items() if k != "pages"}, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    project = args.project.resolve(strict=True)
    target = args.out.resolve()
    check(project.is_file() and project.suffix.lower() == ".mcp", "Expected a local McgsPro project")
    check(not target.exists() and not target.is_relative_to(ROOT), "Choose a new folder outside the skill")
    target.parent.mkdir(parents=True, exist_ok=True)
    original = digest(project.read_bytes())
    with tempfile.TemporaryDirectory(prefix="mcgs-read-") as tmp:
        copy = Path(tmp) / "source.MCP"
        shutil.copyfile(project, copy)
        check(digest(copy.read_bytes()) == original, "Project changed while copying")
        extract = Path(tmp) / "read"
        subprocess.run(["pwsh", "-NoProfile", "-File", str(ROOT / "run.ps1"), "inspect",
                        "-Project", str(copy), "-Out", str(extract)], stdout=subprocess.PIPE,
                       check=True, timeout=120, cwd=tmp)
        export = nt.Export(extract)
        check(export.index["sha256"].lower() == original, "Unexpected extracted project")
        with tempfile.TemporaryDirectory(prefix=".webui-", dir=target.parent) as stage:
            result = Path(stage) / "out"
            result.mkdir()
            run(export, result)
            check(digest(project.read_bytes()) == original, "Project changed while exporting")
            result.rename(target)


if __name__ == "__main__":
    main()
