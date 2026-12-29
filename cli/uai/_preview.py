"""Compose the managed editor, indexed preview documents and native capture APIs."""
from __future__ import annotations

from collections.abc import Mapping
from contextlib import contextmanager

from ._brief import _reported_payload, brief
from .errors import UsageError


def _set_field(doc, group, name, value):
    field = doc.root.get(name)
    if not isinstance(field, dict) or "value" not in field:
        raise UsageError(code="preview_field_unknown",
                         message=f"Check {group}.{name}. Available fields: {', '.join(doc.root)}.")
    slot = field["value"]
    # Only unwrap a known scalar/vector selector. Never guess which part
    # of a compound value (e.g. a transform) the caller meant to change.
    if isinstance(slot, dict) and not isinstance(value, Mapping):
        if len(slot) == 1 and next(iter(slot)) in ("literal", "selected", "components", "path"):
            slot[next(iter(slot))] = value
            return
        raise UsageError(code="preview_value_shape",
                         message=f"Supply the complete value object for {group}.{name}: {list(slot)}.")
    field["value"] = value


class AssetPreview:
    def __init__(self, work, object_path, handle):
        self._work = work
        self._object_path = object_path
        self.handle = handle
        self.closed = None

    def apply(self, *, target=None, **groups):
        """Explicitly submit the preview scope only. No capture or content apply."""
        client = self._work._client
        opened = client.asset.open(at=self._object_path.partition(".")[0])
        self._work.check(opened)
        documents = {}
        for group, fields in groups.items():
            doc = client.draft(opened, preview=group, target=target)
            doc = documents.setdefault(doc.path, doc)
            for name, value in fields.items():
                _set_field(doc, group, name, value)
        # Resolve every field before saving any local group.
        for doc in documents.values():
            doc.save()
        if not documents:
            return None
        return self._work.check(client.asset.apply([opened], scope="preview"))

    def capture(self, destination, **options):
        """Use the current preview. Does not open, save or apply a draft."""
        from .video import capture

        return capture(self._work._client, destination,
                       subject_ref="capture-subject:asset:" + self._object_path, **options)


@contextmanager
def preview_session(work, object_path, timeout):
    """Release our own managed lease even if editing or capture fails."""
    result = work._client.editor.session("asset_editor", "asset:" + object_path,
                                         "policy:asset-editor:open/v1", {"ownership": "managed"})
    _reported_payload(result)
    handle = result.operation
    if handle is None:
        raise RuntimeError(f"No asset editor handle: {brief(result)}")
    preview = AssetPreview(work, object_path, handle)

    def active(observation):
        return observation.payload.get("latest_signal", {}).get("payload", {}).get("phase") == "active"

    try:
        ready = handle.wait(until=active, timeout=timeout)
        if _reported_payload(ready).get("terminal") or not active(ready):
            raise RuntimeError(f"Asset editor did not become active: {brief(ready)}")
        yield preview
    finally:
        try:
            closed = handle.close(timeout=timeout)
            preview.closed = _reported_payload(closed)
            if not preview.closed.get("cleanup_complete"):
                raise RuntimeError(f"Asset editor cleanup incomplete: {brief(closed)}")
        except Exception as exc:
            if handle.recovery_name and hasattr(exc, "add_note"):
                exc.add_note(f"Check operation.recover({handle.recovery_name!r}) before reopening.")
            raise
