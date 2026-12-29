"""Local, source-preserving edits of one SDK-selected HJSON file.

Only file syntax and array/object navigation live here. UE owns all asset
interpretation, validation, merging and publication.
"""
from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
import json
import os
from pathlib import Path
import re
import sys
import tempfile

from .errors import UsageError


def _error(code, message):
    return UsageError(code=code, message=message)


def _omitted_rows(before, after):
    """Identify omitted object rows without treating them as delete instructions."""
    if not isinstance(before, dict) or not isinstance(after, dict):
        return
    for field, rows in before.items():
        kept = after.get(field)
        if not isinstance(rows, dict) or not isinstance(kept, dict):
            continue
        for key, body in rows.items():
            if key not in kept and isinstance(body, dict):
                yield (field, key)


def _set_properties(data, properties):
    for group, fields in (properties or {}).items():
        attrs = data.setdefault("properties", {}).setdefault(group, {})
        for field, literal in fields.items():
            attrs.setdefault(field, {})["value"] = deepcopy(literal)


_NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")


def _pin_literal(item, pin, value):
    """Expand numeric vector shorthand only for explicit, typed template inputs."""
    inputs = item.get("inputs")
    kind = inputs.get(pin) if isinstance(inputs, dict) else None
    if kind == "struct<Vector2D>" or kind == "struct<Vector>":
        # K2 parses Vector as a comma-separated triplet, but Vector2D via
        # UScriptStruct import text. Never rewrite untyped or text pins.
        if isinstance(value, str) and kind == "struct<Vector2D>":
            parts = [s.strip() for s in value.split(",")]
        elif isinstance(value, (tuple, list)) and all(type(v) in (int, float) for v in value):
            parts = list(map(str, value))
        else:
            return deepcopy(value)
        if all(_NUMBER.fullmatch(part) for part in parts):
            if kind == "struct<Vector2D>" and len(parts) == 2:
                return f"(X={parts[0]},Y={parts[1]})"
            if kind == "struct<Vector>" and len(parts) == 3:
                return ",".join(parts)
    return deepcopy(value)


def _object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise _error("draft_duplicate_key", "Duplicate keys in this HJSON object. Edit the source directly.")
    return obj


def _decode(text):
    """Track value ranges using the authoring decoder's own token boundaries."""
    try:
        import hjson
        from hjson.decoder import getNext, make_scanner
    except ImportError as exc:
        raise _error("draft_decoder_unavailable",
                     "Install the SDK authoring extra (hjson 3.1), or use draft_file().") from exc

    decoder = hjson.HjsonDecoder(object_pairs_hook=_object)
    spans = {}

    def tracked(parse, state, scan_once, *args):
        ranges = []

        def one(source, position):
            value, end = scan_once(source, position)
            # A bare number/token may include spaces before a line comment.
            stop = end
            while stop > position and source[stop - 1] in " \t\r\n":
                stop -= 1
            ranges.append((position, stop))
            return value, end

        value, end = parse(state, one, *args)
        spans[id(value)] = ranges
        return value, end

    parse_object, parse_array = decoder.parse_object, decoder.parse_array

    def obj(state, encoding, strict, scan_once, *args):
        def parse(current, one, *rest):
            return parse_object(current, encoding, strict, one, *rest)
        return tracked(parse, state, scan_once, *args)

    decoder.parse_object = obj
    decoder.parse_array = lambda state, scan: tracked(parse_array, state, scan)
    decoder.scan_once, decoder.scan_object_once = make_scanner(decoder)
    value, end = decoder.raw_decode(text)
    if getNext(text, end)[1] != len(text):
        raise hjson.HjsonDecodeError("Extra data", text, end, len(text))
    spans[None] = (getNext(text, 0)[1], end)
    return value, spans


def _json(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


_ARRAY = (list, tuple)  # Both are emitted as arrays by the JSON writer.


def _different_at(actual, requested):
    """Locate a real readback mismatch without re-encoding the whole document."""
    if actual == requested:
        return None
    if isinstance(actual, dict) and isinstance(requested, dict):
        if actual.keys() != requested.keys():
            for source, other in ((requested, actual), (actual, requested)):
                for key in source:
                    if key not in other:
                        return (key,)
        children = requested.items()
    elif isinstance(actual, list) and isinstance(requested, _ARRAY):
        if len(actual) != len(requested):
            return ()
        children = enumerate(requested)
    else:
        return ()
    for key, wanted in children:
        suffix = _different_at(actual[key], wanted)
        if suffix is not None:
            return (key, *suffix)
    return None


def _edits(text, before, after, spans, start, end):
    """Yield disjoint replacements in source order, including nested changes."""
    if isinstance(before, dict) and isinstance(after, dict) and before.keys() <= after.keys():
        ranges = spans.get(id(before), [])
        for (key, child), (a, b) in zip(before.items(), ranges, strict=True):
            yield from _edits(text, child, after[key], spans, a, b)
        added = [k for k in after if k not in before]
        if added:
            # A newline also terminates a final bare value or line comment,
            # including in a braceless document and after a trailing comma.
            newline = "\r\n" if "\r\n" in text else "\n"
            braced = start < end and text[start] == "{"
            at = end - 1 if braced else end
            line = text[text.rfind("\n", 0, at) + 1:at]
            indent = line[:len(line) - len(line.lstrip(" \t"))] if braced else ""
            prefix = indent + "  " if braced else ""
            fields = newline.join(f"{prefix}{_json(k)}: {_json(after[k])}" for k in added)
            yield at, at, newline + fields + newline + indent
    elif isinstance(before, list) and isinstance(after, _ARRAY) and len(before) == len(after):
        for old, new, (a, b) in zip(before, after, spans[id(before)], strict=True):
            yield from _edits(text, old, new, spans, a, b)
    elif type(before) is not type(after) or before != after:
        yield start, end, _json(after)


def _render(text, old, new, spans):
    parts = []
    pos = 0
    for begin, stop, replacement in _edits(text, old, new, spans, *spans[None]):
        parts.extend((text[pos:begin], replacement))
        pos = stop
    if not parts:
        return text
    return "".join((*parts, text[pos:]))


def _key(root, key, *, add_map=False):
    if not isinstance(key, (list, tuple)):
        raise _error("draft_key_invalid", "Use an at/into location with a key array.")
    path = []
    for part in key:
        if (add_map and len(path) + 1 == len(key) and isinstance(root, dict)
                and isinstance(part, str) and part and part not in root):
            return (*path, part)
        if isinstance(root, _ARRAY) and isinstance(part, str) and part.isascii() and part.isdecimal():
            part = int(part)
        if (isinstance(root, _ARRAY) and type(part) is int and 0 <= part < len(root)
                or isinstance(root, dict) and isinstance(part, str) and part in root):
            root = root[part]
            path.append(part)
        else:
            raise _error("draft_key_not_found",
                         f"No local value at {path + [part]!r}. Check the returned key or use draft_file().")
    return tuple(path)


class DraftDocument:
    """One editable snapshot. value selects the hit, root is the entire file."""

    def __init__(self, path: Path, key, *, locate=None, add_map=False):
        self._path = path
        self._locate = locate
        self._locations = {}
        self._original = path.read_bytes()
        self._source = self._original.decode("utf-8-sig")
        self._before, self._spans = _decode(self._source)
        self._key = _key(self._before, key, add_map=add_map)
        self.root = deepcopy(self._before)
        owner = self._get(self._key[:-1]) if self._key and add_map else None
        self._implicit_map = {} if isinstance(owner, dict) and self._key[-1] not in owner else None

    @property
    def path(self):
        return self._path

    @property
    def key(self):
        return self._key

    def _get(self, parts):
        value = self.root
        for part in parts:
            value = value[part]
        return value

    def add(self, item, key=None, *, properties=None, values=None, links=None, single_links=None):
        """Expand one resolved template into its map. Return the new editable body.

        No lookup, write or commit. The public row supplies its destination and
        candidate, including selectors. Use properties={group: {field: value}}.
        Use links for graph inputs. Materials also accept single_links to write the native object form.
        """
        into = item.get("into") if isinstance(item, dict) else None
        entry = item.get("entry") if isinstance(item, dict) else None
        if not isinstance(into, dict) or not isinstance(entry, dict) or len(entry) != 1:
            if isinstance(item, dict) and "query" in item:
                from ._brief import brief
                raise _error("draft_template_invalid", "Choose a resolved row with into and entry. " + brief([item]))
            raise _error("draft_template_invalid", "Select one resolved map entry with into and entry.")
        suggested, body = next(iter(entry.items()))
        name = suggested if key is None else key
        if not isinstance(body, dict) or not isinstance(name, str) or not name:
            raise _error("draft_template_invalid", "Use an object template with a non-empty map key.")
        # An add copies a template into this already selected document. The
        # source asset cannot redirect the write or prevent template reuse.
        # Client.draft(opened, hit) still enforces the original hit identity.
        destination = {"file": into.get("file"), "key": into.get("key", ())}
        address = json.dumps(destination, sort_keys=True)
        if address not in self._locations:
            if self._locate is None:
                raise _error("draft_location_invalid", "Open the destination with client.draft().")
            path, parts = self._locate(destination)
            if path != self._path:
                raise _error("draft_location_invalid", "Template targets another file. Use client.draft(opened, item).")
            self._locations[address] = parts
        # A template can name an optional map on a newly authored parent.
        # Resolve ancestors strictly. Insert only after validating the edit.
        parts = _key(self.root, self._locations[address], add_map=True)
        owner = self._get(parts[:-1]) if parts else None
        missing = isinstance(owner, dict) and parts[-1] not in owner
        target = {} if missing else self._get(parts)
        if not isinstance(target, dict):
            raise _error("draft_template_invalid", "Use direct editing for non-map destinations.")
        if name in target:
            raise _error("draft_key_exists", f"{name!r} already exists. Edit it or supply a distinct key.")
        data = deepcopy(body)
        _set_properties(data, properties)
        provided = set()
        for kind, items in (("value", values), ("array", links), ("single", single_links)):
            for pin, spec in (items or {}).items():
                if pin in provided:
                    raise _error("draft_input_conflict", f"Supply {pin!r} as one literal or connection.")
                provided.add(pin)
                row = data.setdefault("inputs", {}).setdefault(pin, {})
                if kind == "value":
                    row.pop("from", None)
                    row["value"] = _pin_literal(item, pin, spec)
                else:
                    if not isinstance(spec, (list, tuple)) or len(spec) != 2:
                        raise _error("draft_link_invalid", f"Use (source key, output name) for {pin!r}.")
                    source = {"node": spec[0], "pin": spec[1]}
                    row.pop("value", None)
                    row["from"] = [source] if kind == "array" else source
        target[name] = data
        if missing:
            owner[parts[-1]] = target
        return data

    def matches(self, *terms: str) -> list:
        """Return local (key path, leaf value) pairs for names or literal values.

        Search the current file, including unsaved edits. A matching container
        key includes the values below it. Keys also match without whitespace.
        This does not change keys, interpret string values as names or infer UE references.
        """
        needles = tuple(t.casefold() for t in terms if t)
        if not needles:
            return []

        names = tuple("".join(t.split()) for t in needles if t.strip())

        def contains(text, *, key=False):
            if not isinstance(text, str):
                return False
            folded = text.casefold()
            if any(t in folded for t in needles):
                return True
            if not key:
                return False
            joined = "".join(folded.split())
            return any(name in joined for name in names)

        hits = []
        path = []

        def visit(value, matched):
            if (isinstance(value, dict) or isinstance(value, _ARRAY)) and value:
                entries = value.items() if isinstance(value, dict) else enumerate(value)
                for key, child in entries:
                    path.append(key)
                    visit(child, matched or contains(key, key=True))
                    path.pop()
            elif matched or contains(value):
                hits.append((path.copy(), value))

        visit(self.root, False)
        return hits

    @property
    def value(self):
        if self._implicit_map is not None:
            return self._get(self._key[:-1]).setdefault(self._key[-1], self._implicit_map)
        return self._get(self._key)

    @value.setter
    def value(self, replacement):
        if self._key:
            self._get(self._key[:-1])[self._key[-1]] = replacement
        else:
            self.root = replacement

    def save(self) -> bool:
        """Persist local differences only. No UE call, implicit apply or retry."""
        if self._implicit_map == {}:
            owner = self._get(self._key[:-1])
            if owner.get(self._key[-1]) is self._implicit_map:
                # Inspecting an optional destination must not create a file edit.
                del owner[self._key[-1]]
        text = _render(self._source, self._before, self.root, self._spans)
        if text == self._source:
            return False
        parsed, spans = _decode(text)
        mismatch = _different_at(parsed, self.root)
        if mismatch is not None:
            raise _error("draft_edit_mismatch",
                         f"Edited HJSON did not read back as requested at {list(mismatch)!r}. File unchanged.")
        data = text.encode("utf-8-sig" if self._original.startswith(b"\xef\xbb\xbf") else "utf-8")
        omitted = next(_omitted_rows(self._before, parsed), None)
        if omitted is not None:
            print(f"draft: omitted local row {ascii(omitted)}. For explicit UE member deletion "
                  "keep the key and use {'$delete': True} where supported.", file=sys.stderr)
        self._replace(data)
        self._original, self._source = data, text
        self._before, self._spans = parsed, spans
        self._implicit_map = None
        return True

    @contextmanager
    def _staged(self):
        """Publish declarations locally for UE rules. Used on a private document only."""
        original = self._original
        staged = self.save()
        try:
            yield
            self.save()
        except BaseException:
            if staged:
                # Compare with the staged version before restoring even comments
                # and encoding. Never clobber a concurrent edit on lookup failure.
                self._replace(original)
            raise

    def _replace(self, data):
        path = self.path
        tmp = None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".draft-", delete=False) as out:
                tmp = Path(out.name)
                out.write(data)
            if path.resolve() != path or path.read_bytes() != self._original:
                raise _error("draft_changed", "Draft changed on disk. Re-read this file and merge your changes.")
            os.replace(tmp, path)
        finally:
            if tmp is not None:
                tmp.unlink(missing_ok=True)
