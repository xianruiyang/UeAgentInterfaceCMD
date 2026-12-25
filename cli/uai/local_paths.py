"""Private local-path resolution shared by model-facing SDK handles."""

from __future__ import annotations

from pathlib import Path, PurePath, PurePosixPath
from typing import Any

from .errors import UsageError


def find_project_root(connection_source: Path) -> Path:
    candidates = (connection_source.parent, *connection_source.parents, Path.cwd())
    failures = []
    for candidate_index, candidate in enumerate(dict.fromkeys(candidates)):
        try:
            if any(candidate.glob("*.uproject")):
                return candidate.resolve()
        except OSError as exc:
            facts = {"stage": "sdk", "phase": "project_root_search", "candidate_index": candidate_index,
                     "code": "project_root_candidate_unreadable", "exception_type": type(exc).__name__,
                     "message": exc.strerror or "The project-root candidate could not be inspected."}
            for name in ("errno", "winerror"):
                value = getattr(exc, name, None)
                if isinstance(value, int):
                    facts[name] = value
            failures.append(facts)
            continue
    raise UsageError.at_source(
        code="uai_project_root_missing",
        message="the SDK could not locate the current Unreal project root",
        facts={"phase": "project_root_search", "expected_value": "a directory containing a .uproject file",
               **({"diagnostics": failures} if failures else {})},
    )


def resolve_project_relative(
    client: Any,
    value: str | PurePosixPath,
) -> tuple[Path, PurePosixPath]:
    raw = str(value).replace("\\", "/")
    relative = PurePosixPath(raw)
    if not raw or relative.is_absolute():
        raise UsageError.at_source(
            code="project_relative_path_invalid",
            message="use one short project-relative path",
            facts={"property_path": "path", "expected_value": "non-empty project-relative path", "actual_value": raw},
        )
    root = find_project_root(client._connection.source_path)
    absolute = (root / Path(relative)).resolve()
    try:
        absolute.relative_to(root)
    except ValueError:
        raise UsageError.at_source(
            code="project_relative_path_invalid",
            message="project-relative path escapes the current project",
            facts={"property_path": "path", "actual_value": raw},
        ) from None
    return absolute, PurePosixPath(absolute.relative_to(root).as_posix())



def draft_location(client: Any, opened: Any, member: Any = None) -> tuple[Path, Any]:
    """Bind both the physical file and key to the same open reply and hit."""
    from collections.abc import Mapping
    from .result import Result

    def reply(value):
        return value.raise_for_error().payload if isinstance(value, Result) else value

    def invalid(message):
        raise UsageError.at_source(
            code="draft_location_invalid", message=message,
            facts={"property_path": "file", "phase": "draft_file"},
        )

    data = reply(opened)
    key = ()
    if isinstance(data, Mapping):
        root = data.get("draft")
        if member is None:
            member = data.get("file")
            key = data.get("key", ())
    else:
        root = data
    if not isinstance(root, (str, PurePath)) or not root:
        invalid("Use the draft returned by asset.open.")
    project = find_project_root(client._connection.source_path)

    def project_path(value):
        path = Path(str(value).replace("\\", "/"))
        if path.anchor and not path.is_absolute():
            invalid("Use a project-relative or fully qualified draft path.")
        return (project / path).resolve()

    directory = project_path(root)
    workspace = (project / "tmp" / "uai-drafts").resolve()
    if (not directory.is_relative_to(workspace) or directory == workspace
            or not workspace.is_relative_to(project) or not directory.is_dir()):
        invalid("The draft does not belong to the connected project.")
    if member is None:
        # UE records the provider's entry, even when the last open selected a
        # different document. Never choose from sibling files or read base.bin.
        try:
            index = (directory / ".uai" / "entry.bin").resolve()
            if not index.is_relative_to(directory):
                invalid("Invalid draft entry location.")
            entry = index.read_bytes()
            member = entry[1:].decode("utf-8") if entry[:1] == b"\x01" else ""
        except (OSError, UnicodeError):
            member = ""
        relative = Path(member.replace("\\", "/"))
        if not member or relative.anchor or ".." in relative.parts or "\x00" in member:
            invalid("Use the asset.open result or pass the draft's entry filename as the second argument.")
    member = reply(member)
    if isinstance(member, Mapping):
        address = member.get("at", member.get("into", member))
        if not isinstance(address, Mapping):
            invalid("Select a single at or into location.")
        other = address.get("draft", address.get("root"))
        if other:
            # Standard queries shorten the root to a package, while ambiguous
            # profiles retain the actual directory. Compare the entire identity.
            package = "/" + directory.relative_to(workspace).as_posix()
            expected = [package, package + "." + directory.name]
            if not isinstance(other, (str, PurePath)):
                invalid("Invalid location root.")
            if str(other).replace("\\", "/") not in expected and project_path(other) != directory:
                invalid("The selected location belongs to a different draft.")
        member = address.get("file")
        key = address.get("key", ())
    if not isinstance(member, (str, PurePath)) or not member:
        invalid("Select a draft file, not a folder or search result list.")
    name = Path(str(member).replace("\\", "/"))
    if name.anchor and not name.is_absolute():
        invalid("Use a file relative to the draft or its full absolute path.")
    target = (directory / name).resolve()
    if not target.is_relative_to(directory) or target.suffix.lower() != ".hjson":
        invalid("The selected file must be an HJSON document inside this draft.")
    return target, key


def draft_path(client: Any, opened: Any, member: Any = None) -> Path:
    """Resolve an open reply plus a returned at/into location, never the working directory."""
    return draft_location(client, opened, member)[0]

__all__ = ["find_project_root", "resolve_project_relative", "draft_path"]
