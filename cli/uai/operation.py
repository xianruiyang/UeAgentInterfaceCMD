"""Typed client-side custody for long-running operation continuations."""

from __future__ import annotations

from collections.abc import Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from copy import copy, deepcopy
import logging
import math
import time
import uuid
from typing import Any, TYPE_CHECKING

from .errors import UsageError
from . import _operation_recovery as custody
from ._operation_recovery import recovery_path as _recovery_path

if TYPE_CHECKING:
    from .result import Result


_REF_FIELDS = ("operation_id", "owner_lease_id", "server_session_id")


def _require_ref(value: object) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise UsageError.at_source(
            code="operation_ref_invalid",
            message="operation continuation is not a mapping",
            facts={"property_path": "continuation", "expected_value": "mapping", "actual_value": type(value).__name__},
        )
    result = deepcopy(dict(value))
    if any(
        not isinstance(result.get(field), str) or not result[field].strip()
        for field in _REF_FIELDS
    ):
        raise UsageError.at_source(
            code="operation_ref_invalid",
            message="operation continuation is incomplete",
            facts={"property_path": "continuation", "invalid_fields": [field for field in _REF_FIELDS if not isinstance(result.get(field), str) or not result[field].strip()]},
        )
    return result


class OperationHandle:
    """Owns an opaque operation reference and its latest generation."""

    __slots__ = (
        "_client",
        "_operation_ref",
        "_generation",
        "_released",
        "_runtime_session",
        "_terminal_receipt",
        "_recovery_records",
        "_unobserved_accept",
        "_durable_journals",
    )

    def __init__(
        self,
        client: Any,
        operation_ref: Mapping[str, Any],
        generation: int | None = None,
    ) -> None:
        self._client = client
        self._operation_ref = _require_ref(operation_ref)
        self._generation = None
        self._released = False
        self._runtime_session = None
        self._terminal_receipt = None
        self._recovery_records = {}
        self._unobserved_accept = False
        self._durable_journals = ()
        if generation is not None:
            self._set_generation(generation)

    @property
    def released(self) -> bool:
        return self._released

    def __repr__(self) -> str:
        return f"OperationHandle(name={self.recovery_name!r}, released={self._released!r})"

    @property
    def recovery_name(self) -> str | None:
        return next(iter(self._recovery_records), None)

    def _persist(self, payload=None):
        for name, saved in tuple(self._recovery_records.items()):
            updated = custody.with_observation(saved, payload or {})
            updated["state"] = self._machine_state()
            updated["released"] = self._released
            custody.store(self._client, name, updated,
                          expected_ref=saved.get("state", {}).get("operation_ref"))
            self._recovery_records[name] = updated

    @property
    def runtime_session(self):
        return self._runtime_session

    def _set_runtime_session(self, session) -> None:
        self._runtime_session = session
        self._persist()

    def _machine_state(self) -> dict[str, Any]:
        state = {
            "operation_ref": deepcopy(self._operation_ref),
            "generation": self._generation,
        }
        if self._runtime_session is not None:
            state["runtime_session"] = self._runtime_session._machine_state()
        if self._terminal_receipt is not None:
            # Internal synchronous store/restore handoff. Public receipt()
            # constructs its isolated Result at the actual public boundary.
            state["terminal_receipt"] = self._terminal_receipt
        if self._durable_journals:
            state["durable_journals"] = [{"journal_id": handle._journal_id} for handle in self._durable_journals]
        return state

    def _set_generation(self, value: object) -> None:
        if isinstance(value, bool) or not isinstance(value, int):
            raise UsageError(
                code="operation_generation_invalid",
                message="operation generation must be an integer",
            )
        self._generation = value

    def _update(self, command_id: str, result: "Result") -> "Result":
        custody_by_id = {handle._journal_id: handle for handle in self._durable_journals}
        custody_by_id.update({handle._journal_id: handle for handle in result.durable_journals})
        self._durable_journals = tuple(custody_by_id.values())
        payload = result._machine_payload
        if isinstance(payload, Mapping):
            ref = payload.get("operation_ref")
            if ref is not None:
                self._operation_ref = _require_ref(ref)
            if "generation" in payload:
                self._set_generation(payload["generation"])
            if self._runtime_session is not None:
                self._runtime_session._update_from_payload(payload)
            else:
                from .runtime_session import _from_operation_payload

                self._runtime_session = _from_operation_payload(self._client, payload)
            if result.ok and command_id == "operation.receipt" and payload.get("schema") == "uai.long_running.receipt.v1":
                previous_receipt = self._terminal_receipt
                # Result owns this immutable snapshot. Only public receipt()
                # exposes a private copy, just like the recovery writer.
                self._terminal_receipt = dict(result._machine_response)
                try:
                    self._persist(payload)
                except Exception:
                    # A later release on this handle must still acquire the
                    # receipt if this attempt could not save its custody.
                    self._terminal_receipt = previous_receipt
                    raise
                return result
            if result.ok and command_id == "operation.release":
                self._released = True
            if result.ok or result.durable_journals:
                self._persist(payload)
        return result

    def _execute(self, command_id: str, params: Mapping[str, Any]) -> "Result":
        if self._released:
            raise UsageError(
                code="operation_handle_released",
                message="operation handle has already been released",
            )
        # Only a fresh submission may skip the initial read in completion-only
        # waits. Any lifecycle use consumes that opportunity, including failures.
        self._unobserved_accept = False
        return self._update(command_id, self._client._execute_operation_lifecycle(command_id, dict(params)))

    def status(self) -> "Result":
        return self._execute(
            "operation.status", {"operation_ref": self._operation_ref}
        )

    def checkpoint(self, name: str) -> str:
        """Add a readable recovery alias; custody is already saved automatically."""
        if self._released:
            raise UsageError(code="operation_handle_released",
                             message="cannot checkpoint a released operation")
        record = dict(next(iter(self._recovery_records.values()), {
            "schema": "uai.operation.custody/2", "state": {}, "released": False,
        }))
        record.pop("discovered_operation_id", None)
        record["state"] = self._machine_state()
        custody.store(self._client, name, record, expected_ref=self._operation_ref)
        self._recovery_records[name] = record
        return name

    def resume(self) -> "Result":
        return self._resume(False)

    def _result_projection(self, command_id, omit):
        catalog = getattr(self._client, "_binding_catalog", None)
        if omit and catalog is not None:
            binding = catalog.find(command_id)
            if binding and any(p.name == "omit_terminal_result" for p in binding.parameters):
                return {"omit_terminal_result": True}
        return {}

    def _resume(self, omit):
        if self._generation is None:
            raise UsageError(
                code="operation_generation_missing",
                message="operation generation is not available",
            )
        return self._execute(
            "operation.resume",
            {
                "operation_ref": self._operation_ref,
                "expected_generation": self._generation,
                **self._result_projection("operation.resume", omit),
            },
        )

    def cancel(self, reason: str) -> "Result":
        if not isinstance(reason, str) or not reason.strip():
            raise UsageError(
                code="operation_cancel_reason_missing",
                message="operation cancellation reason is required",
            )
        return self._execute(
            "operation.cancel",
            {"operation_ref": self._operation_ref, "reason": reason},
        )

    def receipt(self) -> "Result":
        if self._released and self._terminal_receipt is not None:
            from .result import Result
            from .artifact import _from_payload
            from .asset_durable import _from_payload as _durable_from_payload
            return Result(self._terminal_receipt, long_running=True,
                          artifacts=_from_payload(self._client, self._terminal_receipt.get("payload", {})),
                          durable_journals=tuple({journal._journal_id: journal for journal in (
                              *self._durable_journals, *_durable_from_payload(self._client, self._terminal_receipt))}.values()),
                          runtime_session=self._runtime_session)
        return self._execute(
            "operation.receipt", {"operation_ref": self._operation_ref}
        )

    def reconcile(self) -> "Result":
        if self._generation is None:
            raise UsageError(
                code="operation_generation_missing",
                message="operation generation is not available",
            )
        return self._execute(
            "operation.reconcile",
            {
                "operation_ref": self._operation_ref,
                "expected_generation": self._generation,
            },
        )

    def release(self) -> "Result":
        return self._release(False)

    def _release(self, omit):
        if self._released:
            return self.receipt()
        # Keep the business receipt before the server removes its record.
        if self._terminal_receipt is None:
            receipt = self.receipt()
            if not receipt.ok:
                return receipt
        return self._execute(
            "operation.release", {"operation_ref": self._operation_ref,
                                  **self._result_projection("operation.release", omit)}
        )

    def wait(self, *, timeout=None, poll_seconds=0.1, until=None, on_observation=None):
        """Start accepted work once, then collect progress without replaying it.

        ``until`` can observe a domain readiness condition for a persistent
        session. Completion returns the terminal receipt, including failures.
        A timeout retains custody and does not cancel native work.
        """
        return self._wait(timeout, poll_seconds, until, on_observation)

    def _wait(self, timeout, poll_seconds, until, on_observation, first_status=None, *,
              omit_terminal_result=False, expected_seconds=0):
        if timeout is not None and (isinstance(timeout, bool) or not isinstance(timeout, (int, float))
                                    or not math.isfinite(timeout) or timeout <= 0):
            raise UsageError(code="operation_timeout_invalid", message="timeout must be positive or None")
        if (isinstance(poll_seconds, bool) or not isinstance(poll_seconds, (int, float))
                or not math.isfinite(poll_seconds) or poll_seconds <= 0):
            raise UsageError(code="operation_poll_interval_invalid", message="poll_seconds must be positive")
        if self._released:
            return first_status if first_status is not None else self.receipt()
        deadline = None if timeout is None else time.monotonic() + timeout
        started = time.monotonic()
        calls = {"resume": 0.0, "status": 0.0, "receipt": 0.0, "sleep": 0.0}
        observations = 0

        def timed(name, function):
            before = time.monotonic()
            try:
                return function()
            finally:
                calls[name] += time.monotonic() - before

        def terminal_receipt():
            value = timed("receipt", self.receipt)
            logging.getLogger(__name__).debug(
                "uai operation wait total=%.6f resume=%.6f status=%.6f receipt=%.6f sleep=%.6f observations=%d",
                time.monotonic() - started, calls["resume"], calls["status"],
                calls["receipt"], calls["sleep"], observations)
            return value

        resume = (lambda: self._resume(True)) if omit_terminal_result else self.resume
        # Poll period is measured between dispatches. A completed native call,
        # persistence or observation callback already consumed part of it.
        def schedule_poll():
            now = time.monotonic()
            # Only final-only, known-duration work supplies a hint. Keep early errors
            # observable and return to short polls near the expected end.
            remaining = expected_seconds - (now - started)
            return now + max(poll_seconds, min(0.75, 0.84 * remaining))

        next_poll = None
        if first_status is not None:
            result = first_status
        elif self._unobserved_accept and self._generation is not None and until is None and on_observation is None:
            # resume validates custody/generation before native work. Terminal
            # operations return their snapshot without replaying work.
            next_poll = schedule_poll()
            result = timed("resume", resume)
            error = result.error
            if not result.ok and isinstance(error, Mapping) and error.get("code") == "operation_generation_mismatch":
                # The owner rejects this mismatch before mutation; refresh once
                # and continue through the ordinary observed-state loop.
                next_poll = None
                result = timed("status", self.status)
        else:
            result = timed("status", self.status)
        while result.ok:
            observations += 1
            payload = result._machine_payload
            if (omit_terminal_result and payload.get("terminal") and
                    "latest_signal" not in payload and on_observation is not None):
                # A deferred command may return a large animation report.
                # Download it on the receipt once. Preserve the terminal
                # observer's snapshot envelope and its usual signal fields.
                receipt = terminal_receipt()
                terminal = receipt._machine_payload if receipt.ok else None
                if (isinstance(terminal, Mapping) and terminal.get("operation_ref") == payload.get("operation_ref")
                        and terminal.get("generation") == payload.get("generation")
                        and "latest_signal" in terminal):
                    result = copy(result)
                    result._set_snapshot({**result._machine_response, "payload": {
                        **payload, "latest_signal": terminal["latest_signal"]}})
                on_observation(result)
                return receipt
            if on_observation is not None:
                on_observation(result)
            if payload.get("terminal"):
                return terminal_receipt()
            if until is not None and until(result):
                return result
            if payload.get("error_code") == "native_stop_pending_deadline_exceeded":
                return result
            # Decide from this observation before waiting. In particular
            # "active" is a successful, nonterminal PIE startup.
            now = time.monotonic()
            if next_poll is not None:
                wake = next_poll if deadline is None else min(deadline, next_poll)
                if wake > now:
                    timed("sleep", lambda: time.sleep(wake - now))
            if deadline is not None and time.monotonic() >= deadline:
                raise UsageError(code="operation_wait_timeout",
                                 message="the operation is still pending; recover the saved operation to continue",
                                 diagnostic={"recovery_name": self.recovery_name, "retry_safe": False})
            next_poll = schedule_poll()
            result = timed("resume", resume)
            if first_status is not None:
                first_status = None
                if not result.ok and (result.error or {}).get("code") == "operation_generation_mismatch":
                    # Another client advanced the recovered generation.
                    next_poll = None
                    result = timed("status", self.status)
        return result

    def finish(self, *, timeout=None, poll_seconds=0.1, on_observation=None, expected_seconds=0):
        """Collect the terminal receipt and release this operation's resources."""
        # Final-only consumers fetch the full terminal signal on receipt.
        # Keep the original snapshots for observers and interactive sessions.
        final_only = on_observation is None and self._runtime_session is None
        receipt = self._wait(timeout, poll_seconds, None, on_observation,
                             omit_terminal_result=final_only,
                             expected_seconds=expected_seconds if on_observation is None else 0)
        return self._release_after_wait(receipt)

    def _release_after_wait(self, receipt):
        if self._released or not receipt.ok or receipt._machine_payload.get("schema") != "uai.long_running.receipt.v1":
            return receipt
        release_started = time.monotonic()
        released = self._release(True) if self._terminal_receipt is not None and self._runtime_session is None else self.release()
        logging.getLogger(__name__).debug("uai operation release total=%.6f", time.monotonic() - release_started)
        return receipt if released.ok else released

    def finish_result(self, *, timeout=None, poll_seconds=0.1, on_observation=None):
        """Finish a deferred command and return its original public Result.

        Unlike finish(), this consumes the shared uai.command.result.v1 signal.
        Non-command jobs keep using finish() and their domain-specific receipt.
        A timeout keeps the same recovery record; this never resubmits the command.
        """
        return self._finish_result(timeout, poll_seconds, on_observation)

    def _finish_result(self, timeout=None, poll_seconds=0.1, on_observation=None, first_status=None):
        from .errors import ProtocolError
        from .result import Result

        diagnostics = []

        def collect(observation):
            for diagnostic in observation.diagnostics:
                if diagnostic not in diagnostics:
                    diagnostics.append(diagnostic)
            if on_observation is not None:
                on_observation(observation)

        receipt = self._release_after_wait(self._wait(
            timeout, poll_seconds, None, collect, first_status,
            omit_terminal_result=self._runtime_session is None))
        validation_started = time.monotonic()
        collect(receipt)
        receipt.raise_for_error()
        signal = receipt._machine_payload.get("latest_signal", {})
        response = signal.get("payload") if isinstance(signal, Mapping) else None
        if (not isinstance(signal, Mapping) or signal.get("type_id") != "uai.command.result.v1"
                or not isinstance(response, Mapping) or not isinstance(response.get("command_id"), str)):
            raise ProtocolError.at_source(
                code="operation_command_result_unavailable",
                message="The operation receipt has no deferred command result.",
                facts={"stage": "command_receipt", "expected_value": "uai.command.result.v1",
                       "actual_value": signal.get("type_id") if isinstance(signal, Mapping) else None,
                       "property_path": "/latest_signal/type_id", "retry_safe": False,
                       "recovery_action": f"client.operation.recover({self.recovery_name!r})",
                       "diagnostics": diagnostics},
            )
        projection_started = time.monotonic()
        logging.getLogger(__name__).debug("uai operation receipt_validation total=%.6f", projection_started - validation_started)
        business_response = dict(response)
        business = Result._from_owned_response(business_response)
        for diagnostic in business.diagnostics:
            if diagnostic not in diagnostics:
                diagnostics.append(diagnostic)
        business_response["diagnostics"] = diagnostics
        wrapped = self._client._wrap_result(response["command_id"], Result._from_owned_response(business_response),
                                            allow_operation_handle=False)
        logging.getLogger(__name__).debug("uai operation result_projection total=%.6f", time.monotonic() - projection_started)
        return wrapped

    def close(self, reason="operation close", *, timeout=None, poll_seconds=0.1, on_observation=None):
        """Cancel owned work, drain it, preserve its receipt and release custody."""
        if not self._released:
            current = self.status()
            if not current.ok:
                return current
            if not current._machine_payload.get("terminal"):
                stopped = self.cancel(reason)
                if not stopped.ok:
                    return stopped
        return self.finish(timeout=timeout, poll_seconds=poll_seconds, on_observation=on_observation)


class OperationNamespace:
    """Model-facing operation namespace with typed continuation custody."""

    __slots__ = ("_client", "_generated", "_requested_name", "_world_transition")

    def __init__(self, client: Any, generated: Any) -> None:
        self._client = client
        self._generated = generated
        self._requested_name = ContextVar("uai_operation_recovery_name", default=None)
        self._world_transition: tuple[str, OperationHandle] | None = None

    def _track_world_transition(self, params, handle):
        # Only these policies finish after activation. A partition loader,
        # preview or PIE session must remain under the caller's control.
        if (params.get("family_id") == "world_context" and params.get("policy_id") in (
                "policy:world-context:create-blank/v1", "policy:world-context:set-current/v1")):
            self._world_transition = (params["subject_ref"].removeprefix("world:"), handle)

    @staticmethod
    def _uses_world(command_id, params, package):
        # An implicit editor-world target is just as dependent on a map
        # transition as an explicit level path. A successful write in the
        # outgoing world can otherwise disappear when activation completes.
        if command_id.startswith(("viewport.", "mesh.", "landscape.", "modeling.actor.",
                                  "modeling.voxel.", "pcg.component.", "pcg.partition.")):
            return True
        if command_id in ("pcg.generated_spatial_data.read", "pcg.data_asset.create_from_level",
                          "runtime.scenario.execute", "editor.dirty_resources"):
            return True
        if command_id == "editor.session":
            return params.get("family_id") in ("world_context", "runtime_preview")
        if command_id.startswith("capture."):
            subject = params.get("subject_ref")
            return isinstance(subject, str) and subject.startswith(
                ("capture-subject:viewport:", "capture-subject:actor:"))
        if command_id.startswith("world."):
            target = params.get("target")
            return (not isinstance(target, str) or not target.startswith("/") or
                    target.partition(".")[0].casefold() == package.casefold())

        def references_level(target):
            if isinstance(target, Mapping):
                target = target.get("root")
            if not isinstance(target, str):
                return False
            target = target.replace("\\", "/").rstrip("/").casefold()
            if "/uai-drafts/" in target:
                target = "/" + target.rpartition("/uai-drafts/")[2]
            return target.partition(".")[0] == package.casefold()

        if command_id in ("asset.open", "asset.find"):
            return references_level(params.get("at"))
        if command_id in ("asset.apply", "editor.save_resources"):
            items = params.get("drafts" if command_id == "asset.apply" else "resource_refs")
            return isinstance(items, (list, tuple)) and any(map(references_level, items))
        return False

    def _before_command(self, command_id, params):
        if self._world_transition is None:
            return None
        package, handle = self._world_transition
        if handle.released:
            self._world_transition = None
            return None
        if not self._uses_world(command_id, params, package):
            return None
        result = self._finish_world_transition()
        return result if result is not None and not result.ok else None

    def _finish_world_transition(self):
        """Consume this client's map change once, never resume unrelated saved work."""
        from .result import Result

        if self._world_transition is None:
            return None
        package, handle = self._world_transition
        receipt = handle.finish()
        if handle.released:
            self._world_transition = None
        if not receipt.ok:
            return receipt
        # Receipt transport success and the native map operation are distinct.
        state = receipt._machine_payload
        if (state.get("lifecycle_status") == "native_exited_success" and
                state.get("cleanup_complete") is True and not state.get("error_code") and handle.released):
            return receipt
        code = state.get("error_code") or state.get("lifecycle_status") or "world_transition_pending"
        error = {"code": code, "retry_safe": False, "diagnostic": state.get("diagnostic") or {
            "code": code, "target": package, "message": "The requested map transition did not complete."}}
        if not handle.released and handle.recovery_name:
            error["recovery_action"] = f"client.operation.recover({handle.recovery_name!r})"
        return Result._from_owned_response(
            {**receipt._machine_response, "ok": False, "error": error}, long_running=True,
            operation=handle, artifacts=receipt.artifacts, durable_journals=receipt.durable_journals)

    @contextmanager
    def named(self, name):
        """Choose a readable name before submitting an operation-producing call."""
        _recovery_path(self._client, name)
        token = self._requested_name.set(name)
        try:
            yield
        finally:
            self._requested_name.reset(token)

    def _begin_request(self, command_id, request_id, params):
        name = self._requested_name.get() or "operation-" + uuid.uuid4().hex[:16]
        record = custody.request_record(command_id, request_id, params.get("subject_ref", params.get("target")))
        custody.store(self._client, name, record, reserve=True)
        return name, record

    def _accept_result(self, name, record, result):
        if result.operation is None:
            record["phase"] = "completed"
            record["released"] = True
            custody.store(self._client, name, record)
            return
        result.operation._recovery_records[name] = record
        result.operation._persist(result._machine_payload)
        payload = result._machine_payload
        result.operation._unobserved_accept = (
            result.ok and isinstance(payload, Mapping)
            and payload.get("phase") == "accepted" and payload.get("terminal") is False
            and result.operation._generation is not None
        )

    def from_result(self, result: "Result") -> OperationHandle:
        if not isinstance(result, object) or not hasattr(result, "_machine_payload"):
            raise UsageError(
                code="operation_result_invalid",
                message="result must be a UAI SDK Result",
            )
        existing = result.operation
        if existing is not None:
            return existing
        payload = result._machine_payload
        if not isinstance(payload, Mapping):
            raise UsageError(
                code="operation_result_invalid",
                message="result does not contain an operation snapshot",
            )
        return OperationHandle(
            self._client,
            _require_ref(payload.get("operation_ref")),
            payload.get("generation"),
        )

    def _from_machine_state(self, state: Mapping[str, Any]) -> OperationHandle:
        if not isinstance(state, Mapping):
            raise UsageError(
                code="operation_state_invalid",
                message="operation machine state must be a mapping",
            )
        handle = OperationHandle(
            self._client,
            _require_ref(state.get("operation_ref")),
            state.get("generation"),
        )
        runtime_state = state.get("runtime_session")
        if runtime_state is not None:
            if not isinstance(runtime_state, Mapping):
                raise UsageError(code="operation_state_invalid", message="invalid runtime session custody")
            from .runtime_session import RuntimeSessionHandle

            handle._set_runtime_session(RuntimeSessionHandle._from_machine_state(self._client, runtime_state))
        receipt = state.get("terminal_receipt")
        from .asset_durable import _from_payload as _durable_from_payload
        handle._durable_journals = _durable_from_payload(self._client, state)
        if isinstance(receipt, Mapping):
            payload = receipt.get("payload", {})
            if (receipt.get("ok") is True and isinstance(payload, Mapping)
                    and payload.get("schema") == "uai.long_running.receipt.v1"
                    and payload.get("operation_ref") == handle._operation_ref):
                handle._terminal_receipt = deepcopy(dict(receipt))
        return handle

    def recover(self, name: str) -> OperationHandle:
        """Recover the original operation, including a lost initial response."""
        handle, _ = self._recover(name)
        # Manual recovery can replace a pending map handle in this client.
        # Follow the recovered generation, without adopting other clients' work.
        if self._world_transition is not None:
            package, previous = self._world_transition
            if previous._operation_ref == handle._operation_ref:
                self._world_transition = (package, handle)
        return handle

    def _recover(self, name: str, *, allow_durable=False):
        saved = custody.load(self._client, name)
        state = saved.get("state", {})
        if not isinstance(state, Mapping) or not state.get("operation_ref"):
            request = saved.get("request", {})
            if not request.get("request_id"):
                raise UsageError(code="operation_takeover_required",
                                 message=f"{name!r} was discovered without custody; explicitly take it over")
            if saved.get("released"):
                raise UsageError(code="operation_request_completed",
                                 message="this request completed without a retained operation")
            result = self._client._execute_operation_lifecycle("operation.recover", request)
            if not result.ok:
                self._raise_recovery_error(name, result)
            if result._machine_payload.get("schema") == "uai.long_running.durable_recovery.v1":
                if allow_durable:
                    return None, result
                self._raise_recovery_error(name, result)
            state = result._machine_payload
        handle = self._from_machine_state(state)
        handle._recovery_records[name] = saved
        if saved.get("released") and handle._terminal_receipt is not None:
            handle._released = True
            # Older failure receipts kept the recovery notice but omitted its
            # custody. Ask the existing owner about this original request only.
            # This is discovery of retained output, never another import.
            def has_custody_notice(value):
                if isinstance(value, Mapping):
                    return (value.get("code") == "durable_recovery_custody_available"
                            or any(has_custody_notice(child) for child in value.values()))
                return isinstance(value, (list, tuple)) and any(has_custody_notice(child) for child in value)
            released_receipt = handle.receipt() if allow_durable else None
            if (released_receipt is not None and not released_receipt.durable_journals
                    and has_custody_notice(handle._terminal_receipt) and saved.get("request", {}).get("request_id")):
                recovered = self._client._execute_operation_lifecycle("operation.recover", saved["request"])
                if recovered.ok and recovered.durable_journals:
                    handle._durable_journals = recovered.durable_journals
                    handle._persist()
                    if recovered._machine_payload.get("schema") == "uai.long_running.durable_recovery.v1":
                        return None, recovered
                    released_receipt = handle.receipt()
                else:
                    self._raise_recovery_error(name, recovered)
            return handle, released_receipt
        result = handle.status()
        if not result.ok:
            if (result._machine_response.get("error", {}).get("code") == "operation_not_found"
                    and handle._terminal_receipt is not None
                    and handle._terminal_receipt.get("payload", {}).get("cleanup_complete") is True):
                handle._released = True
                handle._persist()
                return handle, None
            if allow_durable and saved.get("request", {}).get("request_id"):
                recovered = self._client._execute_operation_lifecycle("operation.recover", saved["request"])
                if (recovered.ok and recovered._machine_payload.get("schema")
                        == "uai.long_running.durable_recovery.v1"):
                    return None, recovered
                if not recovered.ok:
                    self._raise_recovery_error(name, recovered)
            self._raise_recovery_error(name, result)
        return handle, result

    @staticmethod
    def _raise_recovery_error(name, result):
        diagnostic = deepcopy((result.error or {}).get("diagnostic", {}))
        diagnostic.update(recovery_name=name, recovery_status="unconfirmed",
                          retry_safe=False, cause_code=(result.error or {}).get("code"))
        raise UsageError(code="operation_recovery_unconfirmed",
                         message="the server could not confirm this custody; no action was replayed",
                         diagnostic=diagnostic)

    def pending(self):
        """List local operation records, including requests with no reply.

        Select the intended record and pass its record["name"] to recover().
        """
        directory = _recovery_path(self._client, "unused").parent
        entries = []
        for path in sorted(directory.glob("*.json")):
            record = custody.load(self._client, path.stem)
            if not record.get("released"):
                entries.append(custody.summary(path.stem, record))
        return entries

    def discover(self):
        """Find retained operations for the authenticated local principal.

        Discovery does not acquire custody or restart any work. This principal
        is shared by authenticated local clients, not a per-agent identity.
        """
        result = self._client._execute_operation_lifecycle("operation.discover", {})
        result.raise_for_error()
        return custody.observe_discoveries(self._client, result._machine_payload.get("operations", []))

    def takeover(self, name):
        """Explicitly replace custody; the previous handle can no longer mutate."""
        saved = custody.load(self._client, name)
        operation_id = saved.get("discovered_operation_id") or saved.get("state", {}).get("operation_ref", {}).get("operation_id")
        if not operation_id:
            raise UsageError(code="operation_takeover_unavailable",
                             message="recover the pending request or discover its operation first")
        result = self._client._execute_operation_lifecycle("operation.takeover", {"operation_id": operation_id})
        result.raise_for_error()
        handle = result.operation or self.from_result(result)
        updated = custody.with_observation(saved, result._machine_payload)
        updated["state"] = handle._machine_state()
        updated["released"] = False
        custody.store(self._client, name, updated, replace=True)
        handle._recovery_records[name] = updated
        return handle

    def forget_checkpoint(self, name: str) -> None:
        """Remove local custody only; does not cancel or release the server operation."""
        custody.forget(self._client, name)

    def plan_execute(self, steps, on_error, atomicity):
        return self._generated.plan_execute(steps, on_error, atomicity)

__all__ = ["OperationHandle", "OperationNamespace"]
