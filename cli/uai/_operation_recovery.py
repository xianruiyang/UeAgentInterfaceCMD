"""Atomic SDK-owned operation custody. No request replay or native cleanup."""

from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import tempfile

from .errors import UsageError
from .local_paths import find_project_root


def recovery_path(client, name: str) -> Path:
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", name):
        raise UsageError(code="operation_recovery_name_invalid",
                         message="use a short operation name containing letters, digits, '_' or '-'")
    root = find_project_root(client._connection.source_path)
    return root / "Saved" / "UeAgentInterface" / "OperationRecovery" / (name + ".json")


@contextmanager
def _lock(directory):
    directory.mkdir(parents=True, exist_ok=True)
    # OS locks are released on process death; a stale file cannot block recovery.
    with (directory / ".custody.lock").open("a+b") as stream:
        if stream.tell() == 0:
            stream.write(b"\0")
            stream.flush()
        stream.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(stream.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            stream.seek(0)
            if os.name == "nt":
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


def _read(path):
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict) or value.get("schema") not in {
        "uai.operation.custody/1", "uai.operation.custody/2"
    }:
        raise ValueError("invalid custody")
    return value


def load(client, name):
    path = recovery_path(client, name)
    try:
        return _read(path)
    except (OSError, ValueError, TypeError):
        raise UsageError(code="operation_recovery_unavailable",
                         message=f"no readable SDK custody was found for {name!r}") from None


def _write(path, record):
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=".checkpoint-", delete=False) as stream:
            temporary = Path(stream.name)
            # Avoid one wrapped file write per token of a command receipt.
            # Keep the same JSON encoding and atomic, synced replacement.
            stream.write(json.dumps(record, ensure_ascii=False))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def store(client, name, record, *, reserve=False, expected_ref=None, replace=False):
    path = recovery_path(client, name)
    try:
        with _lock(path.parent):
            if path.exists():
                previous = json.loads(path.read_text(encoding="utf-8"))
                if reserve:
                    raise UsageError(code="operation_recovery_name_in_use",
                                     message=f"{name!r} already holds a request; recover it or use another name")
                old_ref = previous.get("state", {}).get("operation_ref")
                old_id = previous.get("discovered_operation_id") or (old_ref or {}).get("operation_id")
                new_ref = record.get("state", {}).get("operation_ref") or {}
                incoming_id = record.get("discovered_operation_id") or new_ref.get("operation_id")
                old_request = previous.get("request", {}).get("request_id")
                if ((old_id and old_id != incoming_id)
                        or (not old_ref and old_request and old_request != record.get("request", {}).get("request_id"))
                        or (not replace and old_ref is not None and old_ref != expected_ref)):
                    raise UsageError(code="operation_custody_changed",
                                     message=f"custody for {name!r} changed; the newer recovery record was preserved")
                if previous.get("discovered_operation_id") and not record.get("discovered_operation_id"):
                    record = {**record, "discovered_operation_id": old_id}
            _write(path, record)
    except (OSError, ValueError, TypeError):
        raise UsageError(code="operation_checkpoint_failed",
                         message=f"could not save operation custody for {name!r}",
                         diagnostic={"recovery_name": name}) from None


def has_recoverable_request(client, name):
    """A synchronous response with no operation leaves nothing for a flow to recover."""
    path = recovery_path(client, name)
    if not path.parent.is_dir():
        return False
    with _lock(path.parent):
        if not path.exists():
            return False
        record = load(client, name)
        if (record.get("phase") == "completed" and record.get("released") is True
                and record.get("state") == {} and record.get("request", {}).get("request_id")
                and not record.get("discovered_operation_id")):
            path.unlink()
            return False
        return True


def forget(client, name):
    path = recovery_path(client, name)
    if path.parent.is_dir():
        with _lock(path.parent):
            path.unlink(missing_ok=True)


def observe_discoveries(client, operations):
    if not operations:
        return []
    directory = recovery_path(client, "1").parent
    wanted = {entry["operation_id"] for entry in operations}
    result = []
    try:
        with _lock(directory):
            # Only discovery filenames can be placements. Explicit and pre-submission
            # checkpoints can be numerous and are never implicitly claimed.
            candidates = [path for path in directory.glob("*.json")
                          if re.fullmatch(r"[1-9][0-9]*|discovered-[0-9a-f]{16}", path.stem)]
            # Older clients could copy discovery metadata to a numeric checkpoint.
            # Prefer the original legacy name if both are present.
            candidates.sort(key=lambda path: (path.stem.isdecimal(), len(path.stem), path.stem))
            occupied = set()
            placements = {}
            for path in candidates:
                name = path.stem
                if name.isdecimal():
                    occupied.add(name)
                if not path.is_file():
                    continue
                try:
                    record = _read(path)
                except (FileNotFoundError, IsADirectoryError, ValueError, TypeError):
                    continue  # An invalid slot remains occupied.
                identity = record.get("discovered_operation_id")
                if isinstance(identity, str) and identity in wanted:
                    placements.setdefault(identity, (name, record))

            number = 1
            for entry in operations:
                identity = entry["operation_id"]
                if identity in placements:
                    name, record = placements[identity]
                else:
                    while str(number) in occupied:
                        number += 1
                    name = str(number)
                    occupied.add(name)
                    record = {"schema": "uai.operation.custody/2", "state": {}, "released": False,
                              "request": {"command_id": entry.get("command_id", "")},
                              "discovered_operation_id": identity}
                updated = with_observation(record, entry)
                updated["subject_ref"] = entry.get("subject_ref", "")
                if identity not in placements or updated != record:
                    _write(directory / (name + ".json"), updated)
                placements[identity] = (name, updated)
                result.append(summary(name, updated))
        return result
    except (OSError, ValueError, TypeError):
        raise UsageError(code="operation_checkpoint_failed",
                         message="could not save discovered operation custody") from None


def request_record(command_id, request_id, subject_ref=None):
    return {
        "schema": "uai.operation.custody/2",
        "request": {"command_id": command_id, "request_id": request_id},
        "subject_ref": subject_ref if isinstance(subject_ref, str) else "",
        "state": {}, "phase": "submitted", "released": False,
    }


def with_observation(record, payload):
    # Only these top-level observation fields change. The request is immutable;
    # the operation owner supplies a fresh state before synchronous persistence.
    updated = dict(record)
    for field in ("phase", "lifecycle_status", "terminal", "cleanup_complete"):
        if field in payload:
            updated[field] = payload[field]
    return updated


def summary(name, record):
    return {
        "name": name,
        "command_id": record.get("request", {}).get("command_id", ""),
        "subject_ref": record.get("subject_ref", ""),
        "phase": "released" if record.get("released") else record.get("phase", "unknown"),
        "terminal": record.get("terminal", False),
        "cleanup_complete": record.get("cleanup_complete", False),
    }
