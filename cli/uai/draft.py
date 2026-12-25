"""Local, source-preserving edits of one SDK-selected HJSON file.

Only file syntax and array/object navigation live here. UE owns all asset
interpretation, validation, merging and publication.
"""
from __future__ import annotations

from copy import deepcopy
import json
import os
from pathlib import Path
import tempfile

from .errors import UsageError


def _error(code, message):
    return UsageError(code=code, message=message)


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
    elif isinstance(before, list) and isinstance(after, list) and len(before) == len(after):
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


def _key(root, key):
    if not isinstance(key, (list, tuple)):
        raise _error("draft_key_invalid", "Use an at/into location with a key array.")
    path = []
    for part in key:
        if isinstance(root, list) and isinstance(part, str) and part.isascii() and part.isdecimal():
            part = int(part)
        if (isinstance(root, list) and type(part) is int and 0 <= part < len(root)
                or isinstance(root, dict) and isinstance(part, str) and part in root):
            root = root[part]
            path.append(part)
        else:
            raise _error("draft_key_not_found",
                         f"No local value at {path + [part]!r}. Check the returned key or use draft_file().")
    return tuple(path)


class DraftDocument:
    """One editable snapshot. value selects the hit, root is the entire file."""

    def __init__(self, path: Path, key):
        self._path = path
        self._original = path.read_bytes()
        self._source = self._original.decode("utf-8-sig")
        self._before, self._spans = _decode(self._source)
        self._key = _key(self._before, key)
        self.root = deepcopy(self._before)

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

    def matches(self, *terms: str) -> list:
        """Return local (key path, leaf value) pairs for literal names or values.

        Search the current file, including unsaved edits. A matching container
        key includes the values below it. This does not infer UE references.
        """
        needles = tuple(t.casefold() for t in terms if t)
        if not needles:
            return []

        def contains(text):
            if not isinstance(text, str):
                return False
            folded = text.casefold()
            return any(t in folded for t in needles)

        hits = []
        path = []

        def visit(value, matched):
            if isinstance(value, (dict, list)) and value:
                entries = value.items() if isinstance(value, dict) else enumerate(value)
                for key, child in entries:
                    path.append(key)
                    visit(child, matched or contains(key))
                    path.pop()
            elif matched or contains(value):
                hits.append((path.copy(), value))

        visit(self.root, False)
        return hits

    @property
    def value(self):
        return self._get(self._key)

    @value.setter
    def value(self, replacement):
        if self._key:
            self._get(self._key[:-1])[self._key[-1]] = replacement
        else:
            self.root = replacement

    def save(self) -> bool:
        """Persist local differences only. No UE call, implicit apply or retry."""
        text = _render(self._source, self._before, self.root, self._spans)
        if text == self._source:
            return False
        parsed, spans = _decode(text)
        if parsed != self.root:
            raise _error("draft_edit_mismatch", "Edited HJSON did not read back as requested. File unchanged.")
        data = text.encode("utf-8-sig" if self._original.startswith(b"\xef\xbb\xbf") else "utf-8")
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
        self._original, self._source = data, text
        self._before, self._spans = parsed, spans
        return True
