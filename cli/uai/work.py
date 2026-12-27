"""Shortcuts for repeated SDK use. Native lookup, drafting and publishing keep their owners."""

from __future__ import annotations

from collections.abc import Mapping
import json
import os
from pathlib import Path
import tempfile

from ._brief import _notices, brief
from .errors import UsageError
from .local_paths import resolve_project_relative
from .result import Result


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
        return json.loads(self._path(name).read_text(encoding="utf-8"))

    def check(self, result: Result, save=None):
        """Return public payload, surface warnings and keep server failures as ServerCommandError."""
        self.notices = []
        return self._check(result, save)

    def _check(self, result, save=None, *, page=None):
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

    def addable(self, opened, key, names, *, file=None, save=None):
        """One native where.names lookup per page. Keep order, alternatives, misses and partial evidence."""
        self.notices = []
        if isinstance(opened, Result):
            opened = self._check(opened)
        root = opened["draft"] if isinstance(opened, Mapping) else str(opened)
        at = {"root": root, "key": [key] if isinstance(key, str) else list(key)}
        if file is not None:
            at["file"] = file
        names = [names] if isinstance(names, (str, Mapping)) else list(names)
        args = dict(at=at, want="addable", where={"names": names})
        rows = []
        while True:
            data = self._check(self._client.asset.find(**args), page=args.get("page", 1))
            rows.extend(data["items"])
            next_page = data.get("next_page")
            if not next_page:
                break
            if next_page <= args.get("page", 1):
                raise UsageError(code="work_pagination_invalid", message="The candidate page did not advance.")
            args["page"] = next_page
        if save is not None:
            self.save(save, rows)
        return rows
