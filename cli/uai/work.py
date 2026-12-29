"""Shortcuts for repeated SDK use. Native lookup, drafting and publishing keep their owners."""

from __future__ import annotations

from collections.abc import Mapping
import json
import os
from pathlib import Path
import tempfile

from ._brief import _notices, _property_fields, brief
from .errors import Error, UsageError
from .local_paths import resolve_project_relative
from .result import Result


def _index_rule(payload):
    rule = payload.get("rule") if isinstance(payload, Mapping) else None
    if isinstance(rule, Mapping) and "fields" not in rule:
        fields = _property_fields(rule)
        if fields is not None:
            return dict(payload, rule=dict(rule, fields=fields))
    return payload


class Work:
    """Optional, project-local public JSON receipts. Never a cache of live UE state."""

    def __init__(self, client, directory=None):
        self._client = client
        self.directory = None if directory is None else resolve_project_relative(client, directory)[0]
        self.notices = []

    def _path(self, name) -> Path:
        if self.directory is None:
            raise UsageError(code="work_directory_required", message="Use client.work(project_relative_directory) to keep receipts.")
        if not isinstance(name, str) or not name.strip() or any(ch in '<>:"/\\|?*' or ord(ch) < 32 for ch in name):
            raise UsageError(code="work_name_invalid", message="Use one receipt name without path separators.")
        # Prefix also keeps names such as COM2 safe on Windows. Never follow a receipt symlink.
        path = self.directory / f"uai.{name}.json"
        if path.resolve() != path:
            raise UsageError(code="work_path_invalid", message="Choose a local receipt without links.")
        return path

    def save(self, name, value):
        """Store one JSON value locally. Does not run a command or save an asset."""
        path = self._path(name)
        content = json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
                temp_path = Path(tmp.name)
                tmp.write(content.encode("utf-8"))
            os.replace(temp_path, path)
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)

    def read(self, name):
        """Read a named receipt, not a refresh of the underlying asset."""
        path = self._path(name)
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError as exc:
            # Names are local to this work directory. Never open a near match.
            from difflib import get_close_matches

            try:
                with os.scandir(path.parent) as entries:
                    names = (e.name[4:-5] for e in entries
                             if e.name.startswith("uai.") and e.name.endswith(".json")
                             and len(e.name) <= 105 and e.is_file(follow_symlinks=False))
                    choices = get_close_matches(name, names, n=3, cutoff=0.72)
                if choices:
                    exc.strerror = f"{exc.strerror}. Nearby receipt names: {choices}"
            except OSError:
                pass
            raise

    def check(self, result: Result, save=None):
        """Return public payload, surface warnings and keep server failures as ServerCommandError."""
        self.notices = []
        return self._check(result, save)

    def _check(self, result, save=None, *, page=None, view=None):
        payload = result.payload
        notes = _notices(payload, result.diagnostics)
        if notes:
            if page is not None:
                notes["page"] = page
            self.notices.append(notes)
        if not result.ok:
            if save is not None:
                try:
                    self.save(save, dict(ok=False, payload=payload, error=result.error, diagnostics=result.diagnostics))
                except (OSError, TypeError, ValueError, UsageError) as exc:
                    print(f"Could not save failure receipt {save!r}: {exc}")
            if isinstance(payload, Mapping) and payload.get("issues"):
                print(brief(payload))
            elif notes:
                print(brief(notes))
            result.raise_for_error()
        if notes:
            print(f"work.notices[{len(self.notices) - 1}]", brief(notes))
        if view is not None:
            payload = view(payload)
        if save is not None:
            try:
                self.save(save, payload)
            except (OSError, TypeError, ValueError, UsageError) as exc:
                # The command already completed. Do not invite a second write.
                print(f"Command succeeded. Only receipt {save!r} failed: {exc}. Reuse the returned payload.")
        return payload

    def open(self, at, kind=None, inputs=None, *, profile_id=None, save=None):
        """Open an existing asset, or resolve a unique creation template in its own folder."""
        self.notices = []
        options = {} if profile_id is None else {"profile_id": profile_id}
        if kind is not None:
            folder, _, leaf = str(at).rpartition("/")
            if not folder.startswith("/") or not leaf or not isinstance(kind, str) or not kind.strip():
                raise UsageError(code="work_creation_invalid", message="Specify a new package path and a UE class or factory display name.")
            result = self._client.asset.find(at={"folder": folder}, want="addable", where={"kind": kind}, template=True)
            data = self._check(result)
            rows = data.get("items", [])
            if (len(rows) != 1 or not rows[0].get("create") or data.get("next_page")
                    or any(row.get(field) for row in (data, *rows) for field in ("choose", "options", "pending", "unexamined"))):
                raise UsageError(code="work_creation_choice", message="Choose a creation template with asset.find. " + brief(data))
            create = dict(rows[0]["create"])
            if inputs is not None and not isinstance(inputs, Mapping):
                raise UsageError(code="work_creation_inputs", message="Use a mapping for the creation inputs.")
            if inputs:
                create["inputs"] = {**create.get("inputs", {}), **inputs}
            for need in rows[0].get("needs", []):
                keys = need.get("key", [])
                if len(keys) == 2 and keys[0] == "inputs" and keys[1] not in create.get("inputs", {}):
                    raise UsageError(code="work_creation_inputs", message="Supply inputs for this template. " + brief(data))
            options["create"] = create
        elif inputs is not None:
            raise UsageError(code="work_creation_invalid", message="Inputs belong to a creation template. Specify kind.")
        return self._check(self._client.asset.open(at=at, **options), save)["draft"]

    def _at(self, opened, key, file):
        if isinstance(opened, Result):
            opened = self._check(opened)
        root = opened["draft"] if isinstance(opened, Mapping) else str(opened)
        at = {"root": root, "key": [key] if isinstance(key, str) else list(key)}
        if file is not None:
            at["file"] = file
        return at

    def _find_pages(self, args):
        """Iterate one public query. Keep selection and source constant across pages."""
        while True:
            page = args.get("page", 1)
            data = self._check(self._client.asset.find(**args), page=page)
            yield data
            next_page = data.get("next_page")
            if not next_page:
                return
            if next_page <= page:
                raise UsageError(code="work_pagination_invalid", message="The result page did not advance.")
            args = dict(args, page=next_page)

    def rules(self, opened, key=(), *, file=None, text=None, source=None, all_pages=False, save=None):
        """Read one path, or a sequence of paths in order. An empty path means the root."""
        self.notices = []
        args = {k: v for k, v in (("text", text), ("source", source)) if v is not None}
        at = self._at(opened, key, file)
        paths = at["key"]
        if paths and all(isinstance(path, (list, tuple)) for path in paths):
            rows = []
            for index, path in enumerate(paths):
                try:
                    rows.append(self._rule_at(dict(at, key=list(path)), args, all_pages, None))
                except Error:
                    print(f"rules[{index}] failed at {path!r}")
                    raise
            if save is not None:
                self.save(save, rows)
            return rows
        return self._rule_at(at, args, all_pages, save)

    def _rule_at(self, at, args, all_pages, save):
        if not all_pages:
            return self._check(self._client.asset.find(at=at, want="rules", **args), save, view=_index_rule)
        pages = self._find_pages(dict(args, at=at, want="rules"))
        data = next(pages)
        if data.get("next_page") and isinstance(data.get("items"), list):
            from itertools import chain

            items, details, page = [], [], 1
            for response in chain((data,), pages):
                items.extend(response["items"])
                meta = {k: v for k, v in response.items() if k not in ("items", "next_page")}
                if meta:
                    details.append(dict(page=page, fields=meta))
                page = response.get("next_page")
            data = {"items": items}
            if details:
                data["page_info"] = details
                # A combined result containing even one preview page must
                # never look like an observation of an applied asset.
                if any(item["fields"].get("preview") is True for item in details):
                    data["preview"] = True
        data = _index_rule(data)
        if save is not None:
            self.save(save, data)
        return data

    def place(self, opened, actors, *, file=None, update=False):
        """Create in one local shard (default, returns the document).

        update=True edits existing keys. update="merge" also inserts missing
        keys with a type. Neither mode removes omitted keys or changes a class.
        Both return changed paths. Only asset.apply submits to the editor.
        """
        from ._placement import place

        return place(self, opened, actors, file, update)

    def preview(self, object_path, *, timeout=45):
        """Manage one asset editor session. Only preview.apply explicitly submits preview edits."""
        from ._preview import preview_session

        return preview_session(self, object_path, timeout)

    def addable(self, opened, key, names, *, file=None, save=None):
        """One native where.names lookup per page. Keep order, alternatives, misses and partial evidence."""
        self.notices = []
        at = self._at(opened, key, file)
        names = [names] if isinstance(names, (str, Mapping)) else list(names)
        args = dict(at=at, want="addable", where={"names": names})
        rows = []
        for data in self._find_pages(args):
            rows.extend(data["items"])
        if save is not None:
            self.save(save, rows)
        return rows
