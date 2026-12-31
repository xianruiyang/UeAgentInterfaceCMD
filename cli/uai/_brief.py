"""Small, read-only console views of public results."""
from __future__ import annotations

import json
import sys
from collections.abc import Mapping
from itertools import groupby, islice

from .draft import DraftDocument
from .result import Result
from .artifact import _capture_fields


def _text(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _notices(payload, diagnostics=()):
    """Read only public response envelopes, never arbitrary edited properties."""
    notes = {"result_diagnostics": diagnostics} if diagnostics else {}
    if not isinstance(payload, Mapping):
        return notes
    fields = ("diagnostics", "warnings", "issues", "pending", "unexamined", "miss", "partial", "conflicts",
              "operation_notices")
    notes.update({key: payload[key] for key in fields if payload.get(key)})
    for key in ("content", "preview"):
        section = payload.get(key)
        if isinstance(section, Mapping):
            detail = {k: section[k] for k in fields if section.get(k)}
            if detail:
                notes[key] = detail
    signal = payload.get("latest_signal")
    body = signal.get("payload") if isinstance(signal, Mapping) else None
    if isinstance(body, Mapping):
        receipt = body.get("capture_receipt")
        capture = receipt.get("capture") if isinstance(receipt, Mapping) else None
        for key, section in (("signal", body), ("capture_receipt", receipt), ("capture", capture)):
            if isinstance(section, Mapping):
                detail = {k: section[k] for k in fields if section.get(k)}
                if detail:
                    notes[key] = detail
    return notes


def _reported_payload(result, payload=None):
    """Surface advisories before a convenience API selects just one field."""
    result.raise_for_error()
    if payload is None:
        payload = result.payload
    notes = _notices(payload, result.diagnostics)
    if notes:
        print(brief(notes), file=sys.stderr)
    return payload


def _compact_conflicts(entries):
    """Summarize repeated three-way values only. The original list remains indexable."""
    def signature(row):
        if (isinstance(row, Mapping) and row.get("code") == "value_conflict"
                and row.keys() == {"code", "at", "message", "fix", "opened", "current", "desired"}
                and isinstance(row["at"], Mapping) and "key" in row["at"]):
            return ({k: row[k] for k in ("code", "message", "fix")},
                    {k: v for k, v in row["at"].items() if k != "key"})

    out = []
    for common, rows in groupby(enumerate(entries), lambda pair: signature(pair[1])):
        batch = list(rows)
        first, sample = batch[0]
        if common is None or (len(batch) == 1 and not any(
                isinstance(sample[k], (Mapping, list)) for k in ("opened", "current", "desired"))):
            out.extend(row for _, row in batch)
            continue
        info, location = common
        out.append({**info, "count": len(batch), "at": location,
                    "sample_keys": [row["at"]["key"] for _, row in batch[:3]],
                    "full_payload_indices": [first, batch[-1][0]]})
    return out


def _notice_view(data):
    for key in ("issues", "warnings", "conflicts"):
        rows = data.get(key)
        if isinstance(rows, list) and rows:
            data[key] = _compact_conflicts(rows)
    for key in ("content", "preview"):
        section = data.get(key)
        if isinstance(section, Mapping) and any(section.get(k) for k in ("issues", "warnings", "conflicts")):
            data[key] = _notice_view(dict(section))
    return data


def _sample_rows(items):
    """Pack adjacent successful scalar reads, retaining times and exact operation IDs."""
    rows = []
    pending = []

    def flush():
        if len(pending) < 2:
            rows.extend(pending)
        else:
            groups = []
            for entry in pending:
                op, time = entry["operation"], entry["game_seconds"]
                if (not groups or groups[-1][0] != time
                        or groups[-1][1] + len(groups[-1]) - 2 != op):
                    groups.append([time, op])
                groups[-1].append(entry["value"])
            kinds = list(dict.fromkeys(i["kind"] for i in pending))
            rows.append({"property_get": ["game_seconds", "first_operation", "consecutive_values..."],
                         "kind": kinds[0] if len(kinds) == 1 else [i["kind"] for i in pending],
                         "rows": groups})
        pending.clear()

    for entry in items:
        if (entry.get("type") == "property_get" and entry.get("status") == "succeeded"
                and entry.keys() == {"type", "status", "operation", "game_seconds", "kind", "value"}
                and isinstance(entry["kind"], str) and isinstance(entry["operation"], int)):
            pending.append(entry)
        else:
            flush()
            rows.append(entry)
    flush()
    return rows


def _capture_rows(items):
    """Share columns only across adjacent, clean capture summaries."""
    def columns(item):
        if (item.get("type") == "capture_collection" and item.get("status") == "succeeded"
                and not any(item.get(k) for k in ("failed", "gap_count", "missed_frames",
                                                   "failed_frames", "diagnostics", "warnings", "error"))):
            return item.keys()
        return None

    rows = []
    for keys, entries in groupby(items, columns):
        batch = list(entries)
        if not keys or len(batch) < 3:
            rows.extend(batch)
            continue
        first = batch[0]
        varying = [k for k in keys if any(r[k] != first[k] for r in batch[1:])]
        common = {k: v for k, v in first.items() if k not in varying}
        rows.append({"capture_collection": varying, "common": common,
                     "rows": [[r[k] for k in varying] for r in batch]})
    return rows


def _pins(pins, wired=()):
    if not isinstance(pins, Mapping):
        return _text(pins)
    return ", ".join(
        f"{name}{'*' if name in wired else ''}"
        + ("" if isinstance(kind, Mapping) and not kind else ":" + (kind if isinstance(kind, str) else _text(kind)))
        for name, kind in pins.items()
    )


def _templates(items):
    # A batch can require the same owner for every input. Keep the order and
    # every query, but don't repeat identical paths or choices in the preview.
    if len(items) > 1 and all(isinstance(item, Mapping) and item.keys() == {"query", "miss"}
                              and item["miss"] == items[0]["miss"] for item in items):
        yield _text([item["query"] for item in items]) + " miss=" + _text(items[0]["miss"])
        return
    if len(items) < 2:
        yield from map(_template, items)
        return
    groups = {}
    for i, row in enumerate(items):
        groups.setdefault(_template_identity(row, i), []).append(i)
    if len(groups) == len(items):
        yield from map(_template, items)
        return
    for positions in groups.values():
        # Slot labels refer to the unchanged zero-based native result list.
        # UE chose a name for each request. Prefer a literal match on ties.
        chosen = positions[0]
        for i in positions:
            item = items[i]
            match = item.get("matched_name") or item.get("name")
            if not match and len(positions) > 1 and item.get("entry"):
                body = next(iter(item["entry"].values()))
                candidate = body.get("candidate")
                match = candidate.get("name") if isinstance(candidate, Mapping) else body.get("candidate_name")
            if match and match == item.get("query"):
                chosen = i
                break
        prefix = "all" if len(groups) == 1 else ",".join(map(str, positions))
        yield prefix + " " + _template(items[chosen])


def _template_identity(row, index):
    """Share a label only for the same resolved operation at the same owner."""
    if not isinstance(row.get("query"), str):
        return index
    if row.keys() <= {"query", "matched_name", "create"} and row.get("create"):
        return _text(["create", row["create"]])
    entry, into = row.get("entry"), row.get("into")
    if (not isinstance(entry, Mapping) or len(entry) != 1 or not isinstance(into, Mapping) or not into
            or row.keys() - {"query", "matched_name", "name", "into", "entry", "inputs", "outputs", "connect"}):
        return index
    # A repeated creation request can have a fresh suggested key for each
    # instance. Only an explicit candidate makes that key dispensable here.
    body = next(iter(entry.values()))
    if not isinstance(body, Mapping):
        return index
    candidate = body.get("candidate")
    named = isinstance(candidate, Mapping) and candidate.get("name") or body.get("candidate_name")
    details = {k: row[k] for k in ("inputs", "outputs", "connect") if k in row}
    return _text(["member", into, body if named else [row.get("name"), entry], details])


def _template(row):
    if not isinstance(row, Mapping):
        return _text(row)
    rest = dict(row)
    query = rest.pop("query", "")
    name = rest.pop("name", "")
    entry = rest.get("entry")
    if isinstance(entry, Mapping) and len(entry) == 1:
        key, body = next(iter(entry.items()))
        if isinstance(body, Mapping):
            candidate = body.get("candidate")
            if isinstance(candidate, Mapping) and candidate.get("name"):
                name = candidate["name"]
                for selector in ("select", "choose"):
                    if selector in candidate:
                        rest[selector] = candidate[selector]
            else:
                name = name or body.get("candidate_name") or key
                if "candidate_select" in body:
                    rest["select"] = body["candidate_select"]
            for field in ("inputs", "outputs", "connect", "needs", "pins", "choose"):
                if field in body:
                    if field == "inputs" and not body[field] and "script" in body:
                        continue
                    rest.setdefault(field, body[field])
            del rest["entry"]
            rest.pop("into", None)
    options = rest.get("options")
    if isinstance(options, list) and options:
        # Preserve order and fall back to the full rows if their summaries
        # would hide a distinction between two alternatives.
        names = [_template(item) if isinstance(item, Mapping) and "entry" in item else item
                 for item in options]
        if all(isinstance(v, str) and v for v in names) and len(set(names)) == len(names):
            rest["options"] = names
    # The server chooses one native title for this query. The returned
    # selector and the caller's query remain intact for writing / indexing.
    matched = rest.pop("matched_name", "")
    creation = rest.get("create")
    if isinstance(creation, Mapping) and creation.get("type"):
        name = creation["type"]
        extra = {k: v for k, v in creation.items() if k != "type"}
        if extra:
            rest["create"] = extra
        else:
            del rest["create"]
    title = str(matched or name or query)
    if "inputs" in rest or "outputs" in rest:
        inputs = rest.pop("inputs", {})
        wired = rest.get("connect")
        if isinstance(wired, list) and isinstance(inputs, Mapping) and all(k in inputs for k in wired):
            rest.pop("connect")
        else:
            wired = ()
        title += f"({_pins(inputs, wired)}) → {_pins(rest.pop('outputs', {})) or '()'}"
    return " ".join([title, *(f"{k}={_text(v)}" for k, v in rest.items())]).strip()


def _is_input_rule(row):
    return (isinstance(row, Mapping) and isinstance(row.get("name"), str)
            and "script" in row and "type" in row and "query" not in row)


def _is_rule_list(items):
    return isinstance(items, list) and items and all(_is_input_rule(row) for row in items)


def _rule_rows(items):
    """Group metadata by owner. Keep templates separate from observed values."""
    def owner(row):
        return row["script"], row.get("version", "")

    for identity, grouped in groupby(items, owner):
        rows = list(grouped)
        shared = {key: rows[0][key] for key in ("source", "default_source")
                  if key in rows[0] and all(key in r and r[key] == rows[0][key] for r in rows)}
        title = [str(s) for s in identity if s]
        title.extend(f"{k}={_text(v)}" for k, v in shared.items())
        yield " ".join(title)
        # A switch can expose a different set of pins. In a mixed listing,
        # index unavailable templates after the usable fields. Never collapse
        # observed values, diagnostics, or fields from a newer protocol.
        unavailable = {}
        detailed = []
        for row in rows:
            if ((row.get("visible") is False or row.get("editable") is False)
                    and row.keys() <= _INPUT_TEMPLATE_KEYS):
                state = " ".join(f"{k}={_text(row[k])}" for k in
                                 ("visible", "editable", "static_switch", "visible_if", "edit_if") if k in row)
                unavailable.setdefault(state, []).append(row["name"])
            else:
                detailed.append(row)
        if not unavailable or not detailed:
            yield from _input_rows(rows, shared)
            continue
        yield from _input_rows(detailed, shared)
        yield "Unavailable now (names only, see items for templates):"
        for state, names in unavailable.items():
            yield f"[{state}] {_text(names)}"


_INPUT_TEMPLATE_KEYS = frozenset({
    "script", "version", "name", "type", "into", "entry", "candidates",
    "static_switch", "default_source", "description", "visible", "editable",
    "visible_if", "edit_if",
})


def _input_rows(items, shared):
    # The same switch or enum often occurs on many pins. Print its choices
    # once per type and owner. Preserve the actual UE values AND their labels.
    def type_name(item):
        kind = str(item["type"])
        return kind.rsplit(".", 1)[-1] if kind.startswith("/") else kind

    types = {}
    for item in items:
        types.setdefault(type_name(item), set()).add((str(item["type"]), _text(item.get("candidates"))))
    enums = {}
    groups = {}
    for item in items:
        row = dict(item)
        for key in ("script", "version", *shared):
            row.pop(key, None)
        name = row.pop("name")
        kind = row.pop("type")
        same = len(types[type_name(item)]) == 1
        if same:
            kind = type_name(item)
        row.pop("description", None)
        row.pop("into", None)
        entry = row.pop("entry", None)
        if isinstance(entry, Mapping) and name in entry and not {"stored", "effective"}.intersection(row):
            row["template"] = entry[name]
        if row.get("restore") == {"$inherit": True}:
            del row["restore"]
        if isinstance(row.get("choices"), list) and len(row["choices"]) > 6:
            row["choice_count"] = len(row.pop("choices"))
        choices = row.get("candidates")
        if (isinstance(choices, list) and choices
                and all(isinstance(pair, list) and len(pair) in (2, 3) and all(isinstance(s, str) for s in pair)
                        for pair in choices)
                and len({pair[0] for pair in choices}) == len(choices)):
            options = {value: label for value, label, *_ in choices}
            if same:
                enums[str(kind)] = options
                row.pop("candidates")
            else:
                row["candidates"] = options
        for key in ("template", "effective", "stored"):
            if isinstance(row.get(key), Mapping) and row[key].keys() == {"value"}:
                row[key + ".value"] = row.pop(key)["value"]
        header = " ".join(f"{k}={_text(row.pop(k))}" for k in
                          ("source", "default_source", "static_switch", "visible", "editable") if k in row)
        title = _text(name) if name.strip() != name else name
        groups.setdefault(header, []).append(" ".join([title + ":", str(kind),
                                                       *(f"{k}={_text(v)}" for k, v in row.items())]))
    for kind, options in enums.items():
        yield f"{kind} candidates={_text(options)}"
    for header, lines in sorted(groups.items(), key=lambda pair: bool(pair[0])):
        if header:
            yield f"[{header}]"
        yield from lines


def _property_fields(rule):
    """Index only complete UE property groups, not arbitrary dictionaries or struct members."""
    props = rule.get("properties")
    if not isinstance(props, Mapping) or not props:
        return None
    fields = {}
    for name, group in props.items():
        if not isinstance(group, Mapping) or not all(
            isinstance(spec, Mapping) and "value" in spec for spec in group.values()
        ):
            return None
        fields[name] = list(group)
    return fields


def _field_groups(rule):
    groups = rule.get("fields")
    if isinstance(groups, Mapping) and groups and all(
        isinstance(k, str) and isinstance(v, list) and all(isinstance(f, str) for f in v)
        for k, v in groups.items()
    ):
        return groups
    return None


def _name_list(fields):
    return " ".join(name if name.isidentifier() else _text(name) for name in fields)


def _field_names(groups):
    return " ".join(f"{_name_list([k])}[{_name_list(names)}]" for k, names in groups.items())


def _directory_view(rule):
    """Hide the legacy raw group when the directory is a verified view of it."""
    raw = rule.get("value")
    if not isinstance(raw, Mapping) or "write" not in rule:
        return rule
    fields = rule.get("fields")
    if fields is not None and isinstance(fields, Mapping) and _property_fields({"properties": raw}) is not None:
        if all(isinstance(names, list) and k in raw and all(isinstance(n, str) and n in raw[k] for n in names)
               for k, names in fields.items()):
            return {k: v for k, v in rule.items() if k != "value"}
    props = rule.get("properties")
    if isinstance(props, Mapping) and len(props) == 1 and _property_fields(rule) is not None:
        group = next(iter(props.values()))
        if all(isinstance(raw.get(k), Mapping) and "value" in raw[k] and raw[k]["value"] == v["value"]
               for k, v in group.items()):
            return {k: v for k, v in rule.items() if k != "value"}
    return rule


def _field_rules(queries):
    """Read several named Work.rules receipts together. Factor common catalogs only."""
    rules = []
    for key, data in queries.items():
        if not (isinstance(key, str) and isinstance(data, Mapping) and data.keys() == {"rule"}
                and isinstance(data["rule"], Mapping) and _field_groups(data["rule"])
                and "properties" not in data["rule"]):
            return
        rules.append(_directory_view(data["rule"]))
    shared = {k: v for k, v in rules[0]["fields"].items()
              if all(k in other["fields"] and sorted(other["fields"][k]) == sorted(v) for other in rules[1:])}
    write = rules[0].get("write")
    if not isinstance(write, str) or not all(r.get("write") == write for r in rules[1:]):
        write = None
    if write is not None:
        yield "write " + _text(write)
    if shared:
        yield "fields (all) " + _field_names(shared)
    for label, rule in zip(queries, rules):
        fields = {k: v for k, v in rule["fields"].items() if k not in shared}
        meta = {k: v for k, v in rule.items() if k != "fields" and (k != "write" or write is None)}
        yield " ".join(part for part in (_name_list([label]), _field_names(fields), _text(meta) if meta else "") if part)


def _property_preview(value):
    """Show the addressable layer of a compound default, never its entire subtree."""
    if isinstance(value, Mapping) and value.keys() == {"fields"} and isinstance(value["fields"], Mapping):
        return "fields[" + _name_list(value["fields"]) + "]"
    if isinstance(value, Mapping) and value.keys() == {"owned_object"}:
        owned = value["owned_object"]
        if isinstance(owned, Mapping) and owned.keys() <= {"class_path", "properties"}:
            names = _property_fields(owned)
            if names:
                groups = _field_names(names)
                return f"owned_object({owned.get('class_path', '')}).properties {groups}"
    if isinstance(value, (list, Mapping)) and value:
        return f"<{type(value).__name__} {len(value)}>"
    if isinstance(value, str) and len(value) > 96:
        return f"<string {len(value)}>"
    return _text(value)


def _node_rule(rule):
    """Summarize native property groups, preserving additional rule metadata."""
    groups = _field_groups(rule)
    if groups and "properties" not in rule and "bindings" not in rule:
        yield "fields " + _field_names(groups)
        other = {k: v for k, v in rule.items() if k != "fields"}
        if other:
            yield "rule " + _text(other)
        return
    bindings = rule.get("bindings")
    if isinstance(bindings, Mapping) and bindings and all(
        isinstance(item, Mapping) and item.keys() == {"type", "from"}
        and isinstance(item["type"], str) and isinstance(item["from"], str)
        for item in bindings.values()
    ):
        other = {k: v for k, v in rule.items() if k != "bindings"}
        if other:
            yield "rule " + _text(other)
        groups = {}
        for name, item in bindings.items():
            groups.setdefault(item["type"], []).append(f"{name}={item['from'] or _text('')}")
        for kind, names in groups.items():
            yield f"bindings [{kind}] " + ", ".join(names)
        return
    props = rule.get("properties")
    if not isinstance(props, Mapping) or not props or not all(
        isinstance(group, Mapping) and all(isinstance(v, Mapping) and "value" in v and v.keys() <= {"kind", "value"}
                                          for v in group.values()) for group in props.values()
    ):
        return
    other = {k: v for k, v in rule.items() if k != "properties"}
    if other:
        yield "rule " + _text(other)
    for name, group in props.items():
        fields = []
        for field, spec in group.items():
            kind = f":{spec['kind']}" if "kind" in spec else ""
            fields.append(f"{field}{kind}={_property_preview(spec['value'])}")
        yield f"properties.{name} " + ", ".join(fields)


def _coverage_rows(entries):
    for entry in entries:
        if (not isinstance(entry, Mapping) or entry.get("kind") != "coverage"
                or not isinstance(entry.get("sources"), list)
                or not all(isinstance(s, Mapping) and isinstance(s.get("source"), str) for s in entry["sources"])):
            yield _text(entry)
            continue
        info = dict(entry)
        sources = info.pop("sources", [])
        yield _text(info)
        owner = scope = None
        for source in sources:
            row = dict(source)
            asset = row.pop("owner", None)
            if asset and asset != owner:
                yield str(asset)
            if asset != owner:
                scope = None
            owner = asset
            name = row.pop("source", "")
            status = row.pop("status", "")
            current = row.get("scope")
            if current is not None and current == scope and status == "observed" and not row.get("compile_status"):
                row.pop("scope", None)
            scope = current
            yield " ".join([name, str(status), *(f"{k}={_text(v)}" for k, v in row.items())])


def _saved(row):
    if not isinstance(row, Mapping) or "asset" not in row:
        return _text(row)
    rest = dict(row)
    fields = [str(rest.pop("asset")), str(rest.pop("state", "?"))]
    result = rest.get("result")
    if isinstance(result, Mapping) and set(result) == {"compile_status"}:
        fields.append(str(rest.pop("result")["compile_status"]))
    # The observed sample is not a proof of correctness. Keep it in the
    # payload for comparisons and retain every warning and non-sample field.
    if row.get("state") == "saved":
        rest.pop("observed", None)
    return " ".join(fields + [f"{key}={_text(v)}" for key, v in rest.items()])


def _compact_outcome(data):
    projection = data.get("projection")
    if not isinstance(projection, Mapping) or set(projection) != {"profile_id", "payload"}:
        return data
    item = projection["payload"]
    if (not isinstance(item, Mapping) or item.get("$type") != "verification_outcome"
            or item.get("status") != "verified" or item.get("effect_outcome") != "complete"
            or item.get("diagnostic_code")):
        return data
    row = dict(item)
    diagnostic = row.get("diagnostic")
    # A blank diagnostic carries default severity "error" even on a verified write.
    if isinstance(diagnostic, Mapping) and not any(
            v for k, v in diagnostic.items() if k not in ("severity", "schema")):
        row.pop("diagnostic")
    for name in ("$type", "$schema", "diagnostic_code"):
        row.pop(name, None)
    if not row.get("targets"):
        row.pop("targets", None)
    return {**data, "projection": row}


def _preview_still_view(data):
    """Compact only the display of a successful, restored single asset frame."""
    wrapped = "path" in data and "size" in data
    raw = data.get("capture") if wrapped else data
    if (not isinstance(raw, Mapping) or raw.get("schema") != "uai.long_running.receipt.v1"
            or raw.get("lifecycle_status") != "native_exited_success"
            or not raw.get("cleanup_complete") or raw.get("error_code")):
        return data
    signal = raw.get("latest_signal")
    body = signal.get("payload") if isinstance(signal, Mapping) else None
    receipt = body.get("capture_receipt") if isinstance(body, Mapping) else None
    frame = receipt.get("capture") if isinstance(receipt, Mapping) else None
    if (not isinstance(frame, Mapping) or frame.get("schema") != "uai.viewport_sequence_capture.v1"
            or frame.get("source") != "asset_preview" or frame.get("frame_count") != 1
            or not frame.get("viewport_state_restored") or not frame.get("realtime_state_restored")
            or frame.get("configuration_boundaries") or frame.get("playback_changed_by_capture")
            or receipt.get("frames") or _notices(raw)):
        return data
    init = frame.get("viewport_initialization", {})
    if not isinstance(init, Mapping) or (init.get("performed") and not init.get("fixed_size_restored")):
        return data
    for part in (raw, signal, body, receipt, frame, init, frame.get("first_frame", {}), frame.get("sample", {})):
        if not isinstance(part, Mapping) or any(part.get(k) for k in (
                "diagnostics", "warnings", "issues", "error_code", "error", "missed_frames", "failed_frames")):
            return data
    summary = {k: frame[k] for k in ("asset_path", "target", "view_mode_name", "sample_time_seconds",
                                    "realtime_state_restored", "viewport_state_restored") if k in frame}
    summary.update({k: receipt[k] for k in ("width", "height", "format") if k in receipt})
    # The envelope, errors and truth about restoration must stay visible.
    compact = {k: v for k, v in raw.items() if k not in ("schema", "latest_signal", "error_code")}
    compact["capture"] = summary
    return {**data, "capture": compact} if wrapped else compact


def _viewport_capture(data):
    """Return the effective camera and acquisition details without two full viewport catalogs."""
    if (data.get("schema") != "uai.long_running.receipt.v1" or not data.get("cleanup_complete")
            or data.get("lifecycle_status") != "native_exited_success" or data.get("error_code")):
        return data
    signal = data.get("latest_signal")
    payload = signal.get("payload") if isinstance(signal, Mapping) else None
    receipt = payload.get("capture_receipt") if isinstance(payload, Mapping) else None
    capture = receipt.get("capture") if isinstance(receipt, Mapping) else None
    if not isinstance(capture, Mapping) or capture.get("schema") != "uai.viewport_capture.v1":
        return data
    viewport = receipt.get("viewport")
    if (not isinstance(viewport, Mapping) or not viewport.get("valid") or viewport != capture.get("viewport")
            or not capture.get("display_state_unchanged") or not capture.get("realtime_state_restored")):
        return data
    init = capture.get("viewport_initialization", {})
    if not isinstance(init, Mapping) or (init.get("performed") and not init.get("fixed_size_restored")):
        return data
    summary = {k: v for k, v in receipt.items() if k not in (
        "capture", "viewport", "mechanics_id", "schema", "policy_defaulted", "captured_at_utc",
    )}
    summary.update({k: capture[k] for k in (
        "draws_performed", "display_state_unchanged", "realtime_state_restored",
        "realtime_override_reason", "view_mode_name", "render_path",
    ) if k in capture})
    summary.update({k: viewport[k] for k in (
        "location", "rotation", "fov", "game_view", "viewport_client_index", "selection_reason",
    ) if k in viewport})
    if init.get("performed"):
        summary["extent_source"] = init.get("extent_source")
        summary["fixed_size_restored"] = init["fixed_size_restored"]
    keep = {k: v for k, v in data.items() if k not in ("schema", "latest_signal", "error_code")}
    for source in (signal, payload, receipt, capture, init, viewport):
        for key in ("diagnostics", "warnings", "issues", "error_code", "error"):
            if source.get(key):
                return data
    return {**keep, "capture": summary}


def _draft_outline(document):
    """Read the selection without creating an implicit map through .value."""
    value = document.root
    for part in document.key:
        try:
            value = value[part]
        except (KeyError, IndexError, TypeError):
            return "absent " + _text(document.key)

    def show(item):
        if isinstance(item, Mapping):
            keys = list(islice(item, 8))
            return f"map[{len(item)}] " + _text(keys) + (" …" if len(item) > len(keys) else "")
        if isinstance(item, (list, tuple)):
            return f"array[{len(item)}]"
        if isinstance(item, str) and len(item) > 96:
            return _text(item[:96]) + f" … ({len(item)})"
        return _text(item)

    if not isinstance(value, Mapping) or not value:
        return show(value)
    lines = [f"{_text(key)} {show(item)}" for key, item in islice(value.items(), 12)]
    if len(value) > len(lines):
        lines.append(f"… {len(value) - len(lines)} more keys")
    return "\n".join(lines)


def brief(value: Result | Mapping | list | DraftDocument) -> str:
    """Print-ready result, payload or local draft outline. Never submits a request.

    Candidate inputs with * require links. Use the original entry/into for
    writing and the original readback for validation. Repeated aliases share
    a label with zero-based row indices. Named rule queries can share a field
    directory. A named batch of results, draft documents or rule replies
    keeps the labels and the same diagnostics as separate calls.
    """
    if isinstance(value, DraftDocument):
        return _draft_outline(value)
    lines = []
    if isinstance(value, Result):
        payload = value.payload
        if not value.ok:
            error = value.error
            diagnostic = error.get("diagnostic") if isinstance(error, Mapping) else None
            issues = payload.get("issues") if isinstance(payload, Mapping) else None
            if (isinstance(diagnostic, Mapping) and diagnostic.get("message") and isinstance(issues, list)
                    and any(isinstance(issue, Mapping) and issue.get("code") == diagnostic.get("code")
                            and issue.get("message") == diagnostic["message"] for issue in issues)):
                error = {**error, "diagnostic": {k: v for k, v in diagnostic.items() if k != "message"}}
            lines.append("error " + _text(error))
        if value.diagnostics:
            lines.append("diagnostics " + _text(value.diagnostics))
        value = payload
    # Input rules and creation choices can both have entry/into. Resolve
    # the rule first so a single row keeps the same template and state as a list.
    if _is_input_rule(value) and ("default_source" in value or "into" in value or "source" in value):
        return "\n".join([*lines, *_rule_rows([value])])
    if _is_rule_list(value):
        return "\n".join([*lines, *_rule_rows(value)])
    if isinstance(value, list) and value and all(
        isinstance(row, Mapping) and (isinstance(row.get("rule"), Mapping) or _is_rule_list(row.get("items")))
        for row in value
    ):
        indexed = {str(i): row for i, row in enumerate(value)}
        grouped = list(_field_rules(indexed)) if len(indexed) > 1 else []
        return "\n".join([*lines, *(grouped or [f"{i} {brief(row)}" for i, row in indexed.items()])])
    if isinstance(value, list) and value and all(
        isinstance(row, Mapping) and "query" in row for row in value
    ):
        # Work.addable returns the native rows directly, across pages.
        return "\n".join([*lines, *_templates(value)])
    if not isinstance(value, Mapping):
        return "\n".join([*lines, _text(value)])
    # A consumer may inspect one result of Work.addable (or a choice
    # inside it). Keep the same compact rendering as a batch, without
    # interpreting arbitrary dictionaries with a "query" key as templates.
    if (isinstance(value.get("entry"), Mapping) and isinstance(value.get("into"), Mapping)
            or isinstance(value.get("query"), str) and value.keys() & {
                "miss", "options", "choose", "needs", "create", "matched_name"
            }):
        return "\n".join([*lines, _template(value)])
    if len(value) > 1:
        rendered = list(_field_rules(value))
        if rendered:
            return "\n".join([*lines, *rendered])
    if value and all(
        isinstance(key, str) and (
            isinstance(row, (Result, DraftDocument))
            or isinstance(row, Mapping) and (
                isinstance(row.get("rule"), Mapping) or _is_rule_list(row.get("items"))
            )
        ) for key, row in value.items()
    ):
        return "\n".join([*lines, *(
            f"{_name_list([key])} {brief(row)}" for key, row in value.items()
        )])
    data = _notice_view(_preview_still_view(_viewport_capture(_compact_outcome(dict(value)))))
    if (isinstance(data.get("execution"), Mapping) and "snapshot" in data
            and isinstance(data.get("results"), list) and all(isinstance(r, Mapping) for r in data["results"])):
        execution = dict(data["execution"])
        if execution.get("status") == "succeeded":
            execution.pop("operation_times_ms", None)
            if isinstance(execution.get("completed_operations"), list):
                execution["completed_count"] = len(execution.pop("completed_operations"))
            data["execution"] = execution
        rows = []
        for item in data["results"]:
            if item.get("type") == "capture_collection":
                row = {k: v for k, v in item.items() if k not in ("frames", "overview", "gaps", "chunks", "terminal_frame")}
                row.update(_capture_fields(item))
                row["failed"] = [f for f in item.get("frames", []) if f.get("status") != "succeeded"]
            elif item.get("type") == "property_get" and item.get("status") == "succeeded":
                row = dict(item)
                value_object = item.get("value")
                if isinstance(value_object, Mapping) and isinstance(value_object.get("value"), Mapping):
                    result = value_object["value"]
                    if set(result) == {"literal"}:
                        row.update(kind=value_object.get("kind"), value=result["literal"])
            else:
                row = dict(item)
            rows.append(row)
        data["results"] = _capture_rows(_sample_rows(rows))
    if isinstance(data.get("rule"), Mapping):
        rule = data["rule"] = _directory_view(data["rule"])
        if isinstance(rule.get("fields"), Mapping) and rule["fields"] == _property_fields(rule):
            # Work.rules also exposes a name index for detailed property results.
            # Keep a native partial index if it contains any extra information.
            rule = data["rule"] = {k: v for k, v in rule.items() if k != "fields"}
        rendered = list(_node_rule(rule))
        if rendered:
            lines.extend(rendered)
            del data["rule"]
    items = data.get("items")
    if _is_rule_list(items):
        lines.extend(_rule_rows(data.pop("items")))
    elif isinstance(items, list) and items and all(
        isinstance(row, Mapping) and ("query" in row or "entry" in row or "create" in row
                                      or ("name" in row and "at" not in row))
        for row in items
    ) and any(row.keys() & {"query", "entry", "create", "matched_name"} for row in items):
        lines.extend(_templates(data.pop("items")))
    elif isinstance(items, list) and items and all(
        isinstance(row, Mapping) and row.keys() == {"at"}
        and isinstance(row["at"], Mapping) and row["at"].keys() == {"root"}
        and isinstance(row["at"]["root"], str) for row in items
    ):
        lines.append("items[].at.root")
        lines.extend(row["at"]["root"] for row in data.pop("items"))
    entries = data.get("entries")
    if isinstance(entries, list) and any(
        isinstance(row, Mapping) and row.get("kind") == "coverage" and isinstance(row.get("sources"), list)
        for row in entries
    ):
        lines.extend(_coverage_rows(data.pop("entries")))
    readback = data.get("readback")
    if isinstance(readback, list) and readback:
        lines.extend(_saved(row) for row in data.pop("readback"))
    if data or not lines:
        lines.append(_text(data))
    return "\n".join(lines)
