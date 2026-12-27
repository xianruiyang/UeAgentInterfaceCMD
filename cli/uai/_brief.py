"""Small, read-only console views of public results."""
from __future__ import annotations

import json
import sys
from collections.abc import Mapping
from itertools import groupby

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
        f"{name}{'*' if name in wired else ''}:{kind if isinstance(kind, str) else _text(kind)}"
        for name, kind in pins.items()
    )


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
    title = str(query or name)
    if query and name and name != query:
        title += " → " + str(name)
    if "inputs" in rest or "outputs" in rest:
        inputs = rest.pop("inputs", {})
        wired = rest.get("connect")
        if isinstance(wired, list) and isinstance(inputs, Mapping) and all(k in inputs for k in wired):
            rest.pop("connect")
        else:
            wired = ()
        title += f"({_pins(inputs, wired)}) → {_pins(rest.pop('outputs', {})) or '()'}"
    return " ".join([title, *(f"{k}={_text(v)}" for k, v in rest.items())]).strip()


def _rule_rows(items):
    """Group field metadata once. A default template is never the observed value."""
    owner = None
    for item in items:
        row = dict(item)
        current = (row.pop("script"), row.pop("version", ""))
        if current != owner:
            yield " ".join(str(s) for s in current if s)
            owner = current
        name = row.pop("name")
        kind = row.pop("type")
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
                and all(isinstance(item, list) and len(item) == 2 and isinstance(item[0], str)
                        and isinstance(item[1], str) for item in choices)
                and len({item[0] for item in choices}) == len(choices)):
            row["candidates"] = [item[0] for item in choices]
        yield " ".join([name, str(kind), *(f"{k}={_text(v)}" for k, v in row.items())])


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


def brief(value: Result | Mapping | list) -> str:
    """Print-ready view of a public Result or its payload. Never submits a request.

    Candidate inputs with * require links. Use the original entry/into for
    writing and the original readback for validation. Other shapes render as JSON.
    """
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
    if isinstance(value, list) and value and all(
        isinstance(row, Mapping) and "query" in row for row in value
    ):
        # Work.addable returns the native rows directly, across pages.
        return "\n".join([*lines, *(_template(row) for row in value)])
    if not isinstance(value, Mapping):
        return "\n".join([*lines, _text(value)])
    data = _notice_view(_viewport_capture(_compact_outcome(dict(value))))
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
                row = {k: v for k, v in item.items() if k not in ("frames", "overview", "gaps")}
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
    items = data.get("items")
    if isinstance(items, list) and items and all(
        isinstance(row, Mapping) and isinstance(row.get("name"), str) and "script" in row
        and "type" in row and "query" not in row for row in items
    ):
        lines.extend(_rule_rows(data.pop("items")))
    elif isinstance(items, list) and items and all(
        isinstance(row, Mapping) and ("query" in row or "entry" in row or "create" in row)
        for row in items
    ):
        lines.extend(_template(row) for row in data.pop("items"))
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
