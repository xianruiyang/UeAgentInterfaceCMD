"""PIE flow orchestration. UE owns execution; SDK owns continuation custody."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from copy import deepcopy
from math import isfinite
from pathlib import Path

from ._brief import _notices, _reported_payload
from .errors import Error, UsageError
from ._operation_recovery import has_recoverable_request
from .result import Result
from .local_paths import resolve_project_relative
from .artifact import _capture_fields, _from_payload as _artifacts_from_payload


def _expand_frames(group, artifacts):
    """Bind byte ranges to the same image handles used by existing consumers."""
    chunks = group.get("chunks")
    if chunks is None:
        return
    media = {"jpeg": "image/jpeg", "png": "image/png"}[group["frame_codec"]]
    views = {}
    exposures = list(group.get("frames") or [])
    if group.get("terminal_frame"):
        exposures.append(group["terminal_frame"])
    for frame in exposures:
        if frame.get("status") != "succeeded" or "chunk" not in frame:
            continue
        chunk = frame["chunk"]
        if type(chunk) is not int or not 0 <= chunk < len(chunks):
            raise ValueError("Invalid frame chunk index")
        index = chunks[chunk].get("artifact_index")
        if index is None:
            continue  # Keep the collection's publication error and all available frames.
        handle = artifacts[index]
        start = frame["offset"]
        for dest, field in (("artifact_index", "length"), ("preview_index", "preview_length")):
            if field not in frame:
                continue
            key = (index, start, frame[field])
            if key not in views:
                views[key] = len(artifacts)
                artifacts.append(handle._slice(start, frame[field], media))
            frame[dest] = views[key]
            start += frame[field]


def _flow_result(client, result, diagnostics=()):
    raw = deepcopy(dict(result._machine_response))
    operation_payload = raw.get("payload", {})
    signal = operation_payload.get("latest_signal", {}).get("payload", {})
    flow = deepcopy(signal.get("flow"))
    if not isinstance(flow, dict):
        flow = {
            "execution": {"status": "state_unknown"},
            "results": [],
            "snapshot": {"paused": False, "updated": False},
            "diagnostics": ["flow result unavailable; recover the session without replaying"],
        }
    flow.setdefault("diagnostics", []).extend(diagnostics)
    if notes := _notices(operation_payload):
        flow["operation_notices"] = notes
    artifacts = list(_artifacts_from_payload(client, flow))
    locators = {}

    def associate(value):
        if isinstance(value, dict):
            artifact = value.get("artifact_ref")
            if isinstance(artifact, Mapping) and isinstance(artifact.get("locator"), str):
                locator = artifact["locator"]
                value["artifact_index"] = locators.setdefault(locator, len(locators))
            for child in tuple(value.values()):
                associate(child)
        elif isinstance(value, list):
            for child in value:
                associate(child)

    associate(flow)
    for group in flow.get("results") or []:
        if isinstance(group, dict) and group.get("type") == "capture_collection":
            _expand_frames(group, artifacts)
            group.update(_capture_fields(group))
    raw["payload"] = flow
    raw["ok"] = (result.ok and flow.get("execution", {}).get("status") == "succeeded"
                 and flow.get("snapshot", {}).get("paused") is True
                 and flow.get("snapshot", {}).get("updated") is True
                 and not flow.get("diagnostics"))
    if not raw["ok"] and not raw.get("error"):
        # A successful receipt call can report a failed operation. Preserve its
        # actual failure code; flow diagnostics/results already retain details.
        raw["error"] = {"code": operation_payload.get("error_code") or "pie_flow_incomplete",
                        "retry_safe": operation_payload.get("retry_safe", False)}
        if isinstance(operation_payload.get("diagnostic"), Mapping):
            raw["error"]["diagnostic"] = deepcopy(operation_payload["diagnostic"])
    return Result(raw, artifacts=tuple(artifacts))


def _scope(value):
    if value not in ("player", "cameras", "references", "world"):
        raise ValueError("snapshot must be player, cameras, references or world")
    return value


def _player_steps(parts):
    # Accept native input or reusable groups. No conditional property probes,
    # action injection, transient cameras or writes hidden inside a play turn.
    steps = []
    for part in parts:
        for step in ([part] if isinstance(part, Mapping) else part):
            if (not isinstance(step, Mapping) or step.get("type") not in
                    ("input_key", "input_pointer", "input_scroll", "input_text", "wait")
                    or "until" in step or "at_seconds" in step):
                raise ValueError("play expects sequential player input or game-time waits. Use run for scheduled/debug steps.")
            steps.append(dict(step))
    return steps


class PieSession:
    """A paused PIE with automatic per-flow lifecycle and durable recovery."""

    def __init__(self, client, operation, name):
        self._client = client
        self._operation = operation
        self._name = name
        self._flow_name = name + "-flow"
        self._ref_index = None
        self.last_result = None

    @property
    def snapshot(self):
        result = self._operation.status()
        if not result.ok:
            return result
        from .runtime_session import _runtime_fields
        fields = _runtime_fields(result._machine_payload) or {}
        return {"path": fields.get("workspace_path"),
                "session_active": fields.get("phase") == "active"}

    @staticmethod
    def part(keys=(), ms=None, *, look=None):
        """Build a reusable chord/relative turn over game milliseconds. No binding to a session."""
        chord = (keys,) if isinstance(keys, str) else tuple(keys)
        if (any(not isinstance(k, str) or not k.strip() for k in chord)
                or len({k.casefold() for k in chord}) != len(chord)):
            raise ValueError("Provide distinct UE key names")
        if type(ms) not in (int, float) or not isfinite(ms) or ms <= 0:
            raise ValueError("Provide a positive duration in game milliseconds")
        if look is not None and (len(look) != 2 or not all(type(v) in (int, float) and isfinite(v) for v in look)):
            raise ValueError("look must be a finite relative (dx, dy)")
        middle = (dict(type="wait", duration_ms=ms) if look is None else
                  dict(type="input_pointer", delta=list(look), duration_ms=ms))
        return [*(dict(type="input_key", key=k, event="pressed") for k in chord),
                middle,
                *(dict(type="input_key", key=k, event="released") for k in reversed(chord))]

    def _player_options(self, settings=None):
        """Keep bridge-only preferences with the named operation, never in UE requests."""
        record = self._operation._recovery_records[self._name]
        if settings:
            record["player_options"] = dict(settings)
            self._operation._persist()
        return dict(record.get("player_options", {}))

    def play(self, *parts, view=None, camera=None, fps=12, audio=None, limits=None, paced=True,
             watch_ms=None):
        """Observe native samples with sound, or request a PNG/MP4 by setting view.
        With no parts or watch, observe a paused frame. Recovery is resume, never replay.
        watch_ms adds a bounded, interruptible wait after all explicit actions.
        It uses only images and any enabled game sound from the player surface.
        """
        from . import video
        steps = _player_steps(parts)
        if watch_ms is not None:
            if (type(watch_ms) not in (int, float) or not isfinite(watch_ms) or watch_ms <= 0
                    or camera is not None or view is not None):
                raise ValueError("watch_ms needs positive game milliseconds on a player observation")
            steps.append(dict(type="wait", duration_ms=watch_ms, feedback="play"))
        timed = any(s.get("type") == "wait" or "duration_ms" in s for s in steps)
        movie = timed
        if view is not None:
            path, relative = resolve_project_relative(self._client, view)
            movie = path.suffix.lower() == ".mp4"
            if not movie and path.suffix.lower() != ".png":
                raise ValueError("Use a new project-relative .png or .mp4 path")
            if path.exists():
                raise FileExistsError(path)
        if type(paced) is not bool:
            raise ValueError("paced must be a boolean")
        if camera is not None and (not isinstance(camera, str) or not camera.strip()):
            raise ValueError("Use an existing alias from cameras()")
        if audio is not None and (not movie or type(audio) is not bool):
            raise ValueError("audio is a boolean option for a timed observation or MP4")
        source = (dict(source="pie_output_surface") if camera is None
                  else dict(source="scene_camera", camera=camera))
        if movie:
            if type(fps) not in (int, float) or not isfinite(fps) or fps <= 0:
                raise ValueError("fps must be a positive capture rate")
            if not timed:
                raise ValueError("MP4 needs a timed action or wait. Use PNG for a paused frame.")
            if view is not None:
                video._output(path)
            start = dict(type="capture_start", name="play", interval=1/fps, overview=False, paced=paced,
                         delivery="observation" if view is None else "movie", **source)
            if audio is not None:
                start["audio"] = audio
            steps = [start, *steps, dict(type="capture_stop", name="play")]
        else:
            if view is not None:
                path.parent.mkdir(parents=True, exist_ok=True)
            steps.append(dict(type="capture", **source))

        self.last_result = None
        result = self.run(steps, snapshot="player" if camera is None else "cameras", limits=limits)
        self.last_result = result
        result.raise_for_error()
        if view is None:
            from .pie_observation import Observation
            return Observation(result)
        if movie:
            info = video.encode(result, relative, collection="play")
            fields = ("path", "frames", "seconds", "audio", "status", "missed_frames", "failed_frames")
            out = {key: info[key] for key in fields if key in info}
            if info.get("peak") == 0:
                out["silent_mix"] = True
            return out
        payload = _reported_payload(result)
        shot, = (r for r in payload["results"] if r["type"] == "capture")
        result.artifacts[shot["artifact_index"]].materialize(relative, on_conflict="error")
        return dict(path=str(path), game_seconds=shot["game_seconds"])

    def _current(self):
        snapshot = self.snapshot
        if isinstance(snapshot, Result):
            snapshot.raise_for_error()
        if not snapshot["session_active"] or not snapshot["path"]:
            raise UsageError(code="pie_session_not_ready", message="Inspect the paused session before looking up references")
        try:
            import hjson
        except ImportError as exc:
            raise UsageError(code="draft_decoder_unavailable", message="Install the SDK authoring extra or read Current HJSON") from exc
        current = Path(snapshot["path"]) / "current.hjson"
        return current, hjson

    def cameras(self):
        """List existing camera actors and components, without moving play or its view target."""
        self.run([], snapshot="cameras").raise_for_error()
        current, hjson = self._current()
        with current.open(encoding="utf-8-sig") as stream:
            return hjson.load(stream, object_pairs_hook=dict)["root"]["scene_cameras"]

    def ref(self, alias, name):
        """Resolve one unambiguous published property. Never redirect a write to a guess."""
        matches = self.refs(alias, name)
        exact = [key for key in matches if key.casefold() == alias.casefold()]
        if len(exact) == 1:
            matches = {exact[0]: matches[exact[0]]}
        if len(matches) == 1:
            return next(iter(next(iter(matches.values())).values()))
        candidates = list(matches or self.refs("", name))
        raise UsageError.at_source(code="pie_ref_ambiguous" if matches else "pie_ref_missing",
                                   message="Use an exact published alias and property from refs().",
                                   facts={"alias": alias, "property": name, "candidates": candidates[:8],
                                          "count": len(candidates)})

    def refs(self, alias, *properties):
        """Find published top-level property refs by alias substring and optional property names.

        A player.<role> or <actor>.root_component selector follows the current
        snapshot, without inferring a component from its name. Keys are the
        exact aliases of all matches, including ambiguous instances.
        """
        current, hjson = self._current()
        # Reuse only the published ref index while this session is paused. The
        # full snapshot can be many MB. Neither values nor caller edits survive.
        stat = current.stat()
        identity = (current, stat.st_ino, stat.st_mtime_ns, stat.st_size)
        if self._ref_index is None or self._ref_index[0] != identity:
            with current.open(encoding="utf-8-sig") as stream:
                document = hjson.load(stream, object_pairs_hook=dict)
            if document.get("root", {}).get("snapshot", "world") not in ("world", "references"):
                self.run([], snapshot="references").raise_for_error()
                current, hjson = self._current()
                stat = current.stat()
                identity = (current, stat.st_ino, stat.st_mtime_ns, stat.st_size)
                with current.open(encoding="utf-8-sig") as stream:
                    document = hjson.load(stream, object_pairs_hook=dict)
            index = {}

            def visit(value):
                if isinstance(value, dict):
                    ref = value.get("ref")
                    if isinstance(ref, dict) and ref.get("path") == []:
                        key, name = ref.get("alias"), ref.get("property")
                        if isinstance(key, str) and isinstance(name, str):
                            index.setdefault(key, {})[name] = ref
                    for child in value.values():
                        visit(child)
                elif isinstance(value, list):
                    for child in value:
                        visit(child)

            root = document.get("root", {})
            if root.get("snapshot") == "references":
                # Keep names shared by class. Materialize only matched handles.
                classes = [tuple(cls["properties"]) for cls in root["reference_classes"]]
                index = {key: classes[i] for key, i in root["object_classes"].items()}
            else:
                visit(document)
            roles = {"player." + field.casefold(): target for field, target in root.get("player", {}).items()
                     if isinstance(target, str) and target}
            roots = {actor["alias"]: actor["root_component"] for actor in root.get("actors", [])
                     if actor.get("alias") and actor.get("root_component")}
            self._ref_index = identity, index, roles, roots

        names = {name.casefold() for name in properties}
        token = alias.casefold()
        _, index, roles, roots = self._ref_index
        role = token.removesuffix(".root_component")
        targets = None
        if role.startswith("player."):
            targets = {roles[role]} if role in roles else set()
        if token != role:
            targets = {component for actor, component in roots.items()
                       if (actor in targets if targets is not None else role in actor.casefold())}
        rows = {}
        for key, fields in index.items():
            if not (key in targets if targets is not None else token in key.casefold()):
                continue
            selected = {k: (dict(alias=key, property=k, path=[]) if isinstance(fields, tuple)
                            else deepcopy(fields[k]))
                        for k in fields if not names or k.casefold() in names}
            if selected:
                rows[key] = selected
        return rows

    @staticmethod
    def sample(*refs, count=1, interval_ms=None):
        """Expand into existing property_get and wait steps. Sample immediately, then at intervals."""
        if not refs or type(count) is not int or count < 1:
            raise ValueError("Provide property references and a positive integer sample count")
        if count > 1 and (type(interval_ms) is not int or interval_ms <= 0):
            raise ValueError("Set interval_ms to a positive integer for repeated samples")
        steps = []
        for i in range(count):
            if i:
                steps.append({"type": "wait", "duration_ms": interval_ms})
            steps.extend({"type": "property_get", "ref": ref} for ref in refs)
        return steps

    def run(self, steps: Sequence[Mapping], *, limits=None, watch_refs=(), unwatch_refs=(), snapshot=None):
        """Run once, pause, return ordered results. Never replay a pending flow."""
        if has_recoverable_request(self._client, self._flow_name):
            raise UsageError(code="pie_flow_pending", message="use session.resume() to collect the pending flow; do not replay it")
        parameters = {"steps": deepcopy(list(steps))}
        if snapshot is not None:
            parameters["snapshot"] = _scope(snapshot)
        if limits is not None:
            parameters["limits"] = deepcopy(limits)
        if watch_refs:
            parameters["watch_refs"] = deepcopy(list(watch_refs))
        if unwatch_refs:
            parameters["unwatch_refs"] = deepcopy(list(unwatch_refs))
        runtime = self._operation.runtime_session
        if runtime is None:
            raise UsageError(code="pie_session_not_ready", message="PIE has no paused runtime session")
        with self._client.operation.named(self._flow_name):
            result = runtime.scenario_execute(parameters=parameters)
        if result.operation is None:
            return result
        # An observation/movie has a known minimum nominal timeline. This hint
        # never changes simulation time, command ownership, or a wait deadline.
        hint = 0
        if (steps and steps[0].get("type") == "capture_start" and steps[0].get("delivery")
                and not any("at_seconds" in s or "until" in s for s in steps)):
            # An interruptible wait is a maximum, not time the caller must spend sleeping.
            for step in steps:
                if "feedback" in step:
                    break
                if type(step.get("duration_ms")) in (int, float):
                    hint += step["duration_ms"] / 1000
        return self._finish_flow(result.operation, expected_seconds=hint)

    def _finish_flow(self, operation, *, closing=False, expected_seconds=0):
        self._ref_index = None
        if closing:
            result = operation.close("PIE session close")
        elif expected_seconds > 0:
            result = operation.finish(expected_seconds=expected_seconds)
        else:
            result = operation.finish()
        diagnostics = []
        if operation.runtime_session is not None:
            self._operation._set_runtime_session(operation.runtime_session)
        if operation.released:
            self._client.operation.forget_checkpoint(self._flow_name)
        else:
            diagnostics.append("flow completion is unconfirmed; recovery custody retained")
        return _flow_result(self._client, result, diagnostics)

    def resume(self):
        """Collect an interrupted flow without resubmitting its actions."""
        return self._finish_flow(self._client.operation.recover(self._flow_name))

    def close(self):
        """Cancel any pending flow and end this PIE session through its owner."""
        if has_recoverable_request(self._client, self._flow_name):
            flow = self._client.operation.recover(self._flow_name)
            result = self._finish_flow(flow, closing=True)
            if has_recoverable_request(self._client, self._flow_name):
                return result
        result = self._operation.close("PIE session close")
        if self._operation.released:
            self._client.operation.forget_checkpoint(self._name)
        return result


class PieNamespace:
    def __init__(self, client):
        self._client = client

    def start(self, name="pie-current", *, instance=0, local_player_index=0,
              viewport_width=None, viewport_height=None, snapshot="world", audio=False):
        """Start paused PIE. For play use snapshot="player". Opt into an isolated game mix with audio=True."""
        if has_recoverable_request(self._client, name):
            raise UsageError(code="pie_session_exists", message="recover the existing PIE session or choose another name")
        parameters = {"local_player_index": local_player_index}
        if type(audio) is not bool:
            raise ValueError("audio must be a boolean")
        if audio:
            parameters["audio"] = True
        if _scope(snapshot) != "world":
            parameters["snapshot"] = snapshot
        if viewport_width is not None:
            parameters["viewport_width"] = viewport_width
        if viewport_height is not None:
            parameters["viewport_height"] = viewport_height
        with self._client.operation.named(name):
            result = self._client.editor.session(
                "runtime_preview", f"runtime-subject:pie:{instance}",
                "policy:runtime-session:pie-debug/v2", parameters)
        if result.operation is None:
            result.raise_for_error()
            raise UsageError.at_source(code="pie_start_failed", message="The session reply did not provide an operation handle.",
                             facts={"stage": "session_start", "actual_present": False})
        operation = result.operation
        ready = operation.wait(until=lambda observation:
                               observation.payload.get("latest_signal", {}).get("payload", {}).get("phase") == "active")
        terminal = ready.payload.get("schema") == "uai.long_running.receipt.v1"
        if not ready.ok or operation.runtime_session is None or terminal:
            ready.raise_for_error()
            diagnostic = ready.payload.get("diagnostic")
            if terminal and isinstance(diagnostic, Mapping) and diagnostic:
                raise Error(
                    code=ready.payload.get("error_code") or diagnostic.get("code") or "pie_start_failed",
                    message=f"PIE launch failed; inspect or close the saved result with client.pie.recover({name!r})",
                    diagnostic=diagnostic,
                )
            raise UsageError.at_source(code="pie_start_not_ready", message="PIE did not become ready; recover the saved session to inspect or close it",
                             facts={"stage": "session_ready", "terminal_status": "terminal" if terminal else "pending",
                                         "recovery_action": f"client.pie.recover({name!r})"})
        _reported_payload(ready)
        return PieSession(self._client, operation, name)

    def recover(self, name="pie-current"):
        return PieSession(self._client, self._client.operation.recover(name), name)
