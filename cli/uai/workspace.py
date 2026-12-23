"""Short model-facing custody for one local HJSON workspace."""

from __future__ import annotations

from collections import OrderedDict
import json
from pathlib import Path, PurePosixPath
import logging
import re
import time
from typing import Any, TYPE_CHECKING

from .commands import OMITTED
from .errors import ProtocolError, TransportError, UsageError
from .external_source import ProjectFileHandle
from .local_paths import find_project_root, resolve_project_relative

if TYPE_CHECKING:
    from .result import Result


# Retain the user's ASCII workspace naming policy for UE path compatibility.
_NAME = re.compile(r"^[a-z0-9][a-z0-9_-]*$")

_COMPONENT_ROW = re.compile(r"[ \t\r\n]*\{ components: (\[[-+0-9.eE, ]+\]) \}")
_ARRAY_END = re.compile(r"[ \t\r\n]*\]")


def load_hjson(path: str | Path) -> Any:
    """Read a local authoring file, preserving hjson's default order and number types."""
    import hjson  # optional authoring dependency, never needed by the transport

    text = Path(path).read_text(encoding="utf-8-sig")
    decoder = hjson.HjsonDecoder(object_pairs_hook=OrderedDict)
    scanner = getattr(hjson.decoder, "make_scanner", None)
    if not scanner or not hasattr(decoder, "parse_array"):
        return decoder.decode(text)
    normal_array = decoder.parse_array

    def number(token):
        value = float(token)
        integer = int(value)
        return integer if integer == value and abs(value) < 1e10 else value

    # Hook only actual array tokens, never replace text in strings or comments.
    # The exporter emits dense vector/quaternion rows with JSON numeric payloads.
    # If any row differs, delegate the entire array at its original position.
    decode_numbers = json.JSONDecoder(parse_float=number).decode

    def read_array(source, scan_once):
        data, pos = source
        rows = []
        # Constant vector tracks frequently repeat thousands of times. Only
        # reuse the last exact token in this array and never alias its list.
        previous = None
        while match := _COMPONENT_ROW.match(data, pos):
            token = match[1]
            if token == previous:
                components = components.copy()
            else:
                try:
                    components = decode_numbers(token)
                except (ValueError, OverflowError):
                    break
                previous = token
            rows.append(OrderedDict(components=components))
            pos = match.end()
        else:
            if rows and (end := _ARRAY_END.match(data, pos)):
                return rows, end.end()
        return normal_array(source, scan_once)

    decoder.parse_array = read_array
    decoder.scan_once, decoder.scan_object_once = scanner(decoder)
    return decoder.decode(text)


def _validate_name(name: str) -> None:
    if not isinstance(name, str) or not _NAME.fullmatch(name):
        raise UsageError(
            code="workspace_name_invalid",
            message=(
                "workspace name is a short name, not a directory path; "
                "use lowercase letters or digits first, then lowercase letters, digits, underscores or hyphens "
                "(for example name='my_asset'). The SDK creates tmp/uai-workspaces/<name>; "
                "edit files under the returned workspace.path"
            ),
        )


def _finish_hjson_import(client, result, *, recovery_name=None, operation=None):
    """Use existing operation custody while keeping imports as one SDK call."""
    from .result import Result
    from .errors import ServerCommandError

    operation = operation or result.operation
    if operation is None:
        return result
    diagnostics = list(result.diagnostics)
    name = recovery_name or operation.recovery_name
    latest_response = dict(result._machine_response)
    durable_custody = {handle._journal_id: handle for handle in result.durable_journals}

    def collect(observation):
        nonlocal latest_response
        latest_response = dict(observation._machine_response)
        for handle in observation.durable_journals:
            durable_custody[handle._journal_id] = handle
        for diagnostic in observation.diagnostics:
            if diagnostic not in diagnostics:
                diagnostics.append(diagnostic)

    try:
        if recovery_name is None:
            business = operation.finish_result(on_observation=collect)
        else:
            business = operation._finish_result(on_observation=collect, first_status=result)
        finalize_started = time.monotonic()
        collect(business)
        refresh_pending = business.payload.get("workspace_refresh", {}).get("status") == "pending"
        if operation.released and name is not None and business.ok and not refresh_pending:
            client.operation.forget_checkpoint(name)
        business_response = dict(business._machine_response)
        business_response["diagnostics"] = diagnostics
        if name is not None and (not business.ok or refresh_pending):
            # A released native operation can still own unfinished HJSON output
            # and durable custody. Preserve its terminal checkpoint across clients.
            if not business.ok:
                error = dict(business_response.get("error", {}))
                error["recovery_action"] = f"resume_import:{name}"
                business_response["error"] = error
            elif isinstance(business_response.get("payload"), dict):
                refresh = dict(business_response["payload"].get("workspace_refresh", {}))
                refresh["recovery_action"] = f"resume_import:{name}"
                business_response["payload"] = {**business_response["payload"], "workspace_refresh": refresh}
        wrapped = client._wrap_result("content_graph.import_workspace", Result._from_owned_response(business_response),
                                      allow_operation_handle=False)
        wrapped._durable_journals = tuple(durable_custody.values())
        logging.getLogger(__name__).debug("uai hjson_import_finalize total=%.6f", time.monotonic() - finalize_started)
        return wrapped
    except ServerCommandError as error:
        collect(error.result)
        failed = dict(error.result._machine_response)
        failed["diagnostics"] = diagnostics
        wrapped = client._wrap_result("content_graph.import_workspace", Result._from_owned_response(failed),
                                      allow_operation_handle=False)
        wrapped._durable_journals = tuple(durable_custody.values())
        raise ServerCommandError(result=wrapped) from error
    except ProtocolError as error:
        if error.code == "operation_command_result_unavailable":
            raise ProtocolError.at_source(code="hjson_import_result_unavailable",
                                message="The import receipt has no command reply.",
                                facts={**error.diagnostic, "stage": "import_receipt",
                                       "recovery_action": f"resume_import:{name}",
                                       "diagnostics": diagnostics}) from error
        error.diagnostic.setdefault("diagnostics", []).extend(diagnostics)
        raise
    except TransportError as error:
        # The submitted mutation may still finish. Do not submit it again or
        # delete custody; recover the same existing operation after transport returns.
        pending = dict(latest_response)
        pending["diagnostics"] = diagnostics
        pending["ok"] = False
        pending["error"] = {
            "code": error.code,
            "message": f"Import outcome is pending; resume with client.content_graph.resume_import('{name}')",
            "recovery_action": f"resume_import:{name}",
            "mutation_may_have_started": True,
            "retry_safe": False,
            "diagnostic": {**error.diagnostic, "recovery_action": f"resume_import:{name}",
                           "mutation_may_have_started": True, "retry_safe": False},
        }
        return Result._from_owned_response(pending, long_running=True, operation=operation,
                      durable_journals=tuple(durable_custody.values()))


class HjsonWorkspaceHandle:
    """Own the absolute machine path while exposing one short relative path."""

    __slots__ = ("_client", "_absolute_path", "_target", "_result", "_path")

    def __init__(
        self,
        client: Any,
        *,
        target: str,
        name: str,
        result: "Result | None" = None,
        path: str | PurePosixPath | None = None,
    ) -> None:
        if path is None:
            _validate_name(name)
            root = find_project_root(client._connection.source_path)
            relative = PurePosixPath("tmp") / "uai-workspaces" / name
            absolute = (root / Path(relative)).resolve()
        else:
            if name != "current":
                raise UsageError(code="workspace_source_ambiguous", message="Use either name or path for an existing workspace")
            absolute, relative = resolve_project_relative(client, path)
        self._client = client
        self._absolute_path = absolute
        self._target = target
        self._result = result
        self._path = relative

    @property
    def path(self) -> PurePosixPath:
        return self._path

    def __repr__(self) -> str:
        return f"HjsonWorkspaceHandle(path={self._path.as_posix()!r})"

    @property
    def result(self) -> "Result | None":
        """Export result, or None when an existing workspace was opened locally."""
        return self._result

    def scene_context(self, **options) -> "SceneAnalysisHandle":
        """Read the draft and its neighborhood. surface_overlap='exists' or 'fragments' adds a read-only surface report."""
        return self._analyze("world.scene_context", options)

    def geometry_overlap(self, **options) -> "SceneAnalysisHandle":
        """Inspect the unapplied draft. region_mode='exists' or 'fragments' checks the changed regions for overlapping surfaces."""
        return self._analyze("world.geometry_overlap", options)

    def _analyze(self, command: str, options) -> "SceneAnalysisHandle":
        if "workspace_root" in options:
            raise UsageError(code="scene_analysis_workspace_owned", message="The workspace handle owns workspace_root")
        result = self._client.execute(command, {"input": {"workspace_root": str(self._absolute_path), **options}})
        if result.operation is not None:
            result = result.operation.finish_result()
        result.raise_for_error()
        return SceneAnalysisHandle(self._client, result)

    def import_changes(self, *, analysis: "SceneAnalysisHandle | None" = None) -> "Result":
        source = {"kind": "directory", "path": str(self._absolute_path)}
        return self._client._import_hjson_workspace(
            self._target,
            source,
            analysis_ref=analysis._reference if analysis is not None else OMITTED,
        )


class SceneAnalysisHandle:
    """Versioned native analysis. Pages and both projections reuse the same preparation."""

    __slots__ = ("_client", "_reference", "result")

    def __init__(self, client, result):
        self._client = client
        self.result = result
        self._reference = result.payload["analysis"]["analysis_ref"]

    def __repr__(self):
        return "SceneAnalysisHandle(status=%r)" % self.result.payload["analysis"].get("status")

    def _query(self, command, options):
        result = self._client.execute(command, {"input": {**options, "analysis_ref": self._reference}})
        if result.operation is not None:
            result = result.operation.finish_result()
        result.raise_for_error()
        return SceneAnalysisHandle(self._client, result)

    def scene_context(self, **options):
        return self._query("world.scene_context", options)

    def geometry_overlap(self, **options):
        return self._query("world.geometry_overlap", options)


class ContentGraphNamespace:
    """Generated content-graph API with SDK-owned workspace paths."""

    __slots__ = ("_client", "_generated")

    def __init__(self, client: Any, generated: Any) -> None:
        self._client = client
        self._generated = generated

    def export_workspace(
        self,
        target: str,
        *,
        name: str = "current",
        profile_id=OMITTED,
        source=OMITTED,
        export_mode=OMITTED,
        workspace_format=OMITTED,
    ) -> HjsonWorkspaceHandle:
        """Export a complete HJSON workspace.

        The default committed mode publishes pending successful HJSON commits for
        supported consumers. Explicit incremental includes external UE changes;
        explicit full rebuilds. Missing committed evidence leaves synchronization
        pending with a diagnostic and never imports external state implicitly.
        Empty directories always initialize fully. No mode replays native imports.
        Supported formats are v2 through v6. New destinations default to v6.
        Omitting the format preserves existing v4, v5 or v6 workspaces. Use an
        empty destination when selecting a different format.
        Explicit v2/v3 full exports remain supported. Local directory imports
        and committed refresh require v4, v5 or v6 with the required data.
        """
        _validate_name(name)
        root = find_project_root(self._client._connection.source_path)
        absolute = (root / "tmp" / "uai-workspaces" / name).resolve()
        result = self._client._export_hjson_workspace(
            target,
            str(absolute),
            profile_id=profile_id,
            source=source,
            export_mode=export_mode,
            workspace_format=workspace_format,
        )
        return HjsonWorkspaceHandle(
            self._client,
            target=target,
            name=name,
            result=result,
        )

    def open_workspace(
        self,
        target: str,
        *,
        name: str = "current",
        path: str | PurePosixPath | None = None,
    ) -> HjsonWorkspaceHandle:
        """Open an existing directory without export, writes or manifest parsing.

        Use name for tmp/uai-workspaces/<name>, or path for an existing
        project-relative directory. Both use the same server validation,
        native operation and recovery custody on import_changes().
        The returned handle has no export result (result is None).
        """
        return HjsonWorkspaceHandle(self._client, target=target, name=name, path=path)

    def import_file(
        self,
        target: str,
        source: ProjectFileHandle | str | PurePosixPath,
    ) -> "Result":
        handle = (
            source
            if isinstance(source, ProjectFileHandle)
            else ProjectFileHandle(self._client, source)
        )
        return self._client._import_hjson_workspace(
            target,
            {"kind": "single_file", "path": handle._wire_value()},
        )

    def import_inline(
        self,
        target: str,
        document: str,
    ) -> "Result":
        """Import HJSON or JSON text; serialize Python mappings before calling."""
        return self._client._import_hjson_workspace(
            target,
            {"kind": "inline", "document": document},
        )

    def resume_import(self, recovery_name: str) -> "Result":
        """Get a timed-out import's actual reply without resubmitting its changes."""
        from .result import Result
        operation, observed = self._client.operation._recover(recovery_name, allow_durable=True)
        if operation is None:
            recovered = observed
            response = dict(recovered._machine_response)
            response["ok"] = False
            committed = recovered._machine_payload.get("status") == "committed"
            response["error"] = {"code": "operation_applied_workspace_refresh_pending" if committed else "operation_outcome_unconfirmed",
                "message": "The native transaction committed; workspace synchronization is not confirmed. Do not replay it." if committed else
                "The original native outcome is unconfirmed; durable recovery custody is available without replay.",
                "asset_applied": committed, "retry_import": False, "retry_safe": False,
                "recovery_action": "refresh_workspace_without_replaying_import" if committed else "inspect_original_durable_journals"}
            return Result._from_owned_response(response, durable_journals=recovered.durable_journals)
        result = observed if observed is not None else operation.receipt()
        return _finish_hjson_import(self._client, result, recovery_name=recovery_name, operation=operation)

    def __getattr__(self, name):
        if name == "import_workspace":
            raise AttributeError(
                "use HjsonWorkspaceHandle.import_changes()"
            )
        return getattr(self._generated, name)


__all__ = ["ContentGraphNamespace", "HjsonWorkspaceHandle"]
