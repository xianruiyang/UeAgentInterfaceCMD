"""Direct observation of a paused PIE turn. Sampling and presentation are independent."""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path

from .artifact import ArtifactHandle
from .local_paths import resolve_project_relative


def _sound_events(track, origin):
    """Use transients in the recorded mix, without consulting events in the world."""
    if track is None:
        return []
    import wave
    events = []
    with wave.open(str(track._absolute_path), "rb") as source:
        if source.getsampwidth() != 2:
            return []
        rate = source.getframerate()
        window = max(1, round(.02 * rate))
        envelope = 0.
        while source.tell() < source.getnframes():
            now = origin + source.tell() / rate
            samples = memoryview(source.readframes(window)).cast("h")
            if not samples:
                break
            peak = max(max(samples), -min(samples)) / 32768
            rise = max(0., peak - 1.45 * envelope)
            if rise > .015:
                if not events or now - events[-1][0] > .23:
                    events.append((now, rise))
                elif rise > events[-1][1]:
                    events[-1] = (now, rise)
            envelope = max(peak, .82 * envelope)
    return events


def _highlights(frames, begin, end, events):
    """Distribute previews across time, favoring picture changes and audible onsets."""
    import math
    length = end - begin
    margin = min(.09, length / 5)
    candidates = [f for f in frames if begin + margin < f["game_seconds"] < end - margin]
    if not candidates:
        return []
    changes = sorted(f.get("change", 0.) for f in candidates)
    motion = changes[int(.85 * len(changes))]
    # A small moving region can matter even when most pixels are stationary.
    # Bound quiet spans and give short active intervals intermediate coverage.
    period = .43 if motion > .08 else .72 if motion > .02 else 1.25
    audible = [(t, strength) for t, strength in events if begin <= t <= end]
    active = motion > .002 or audible
    count = max(1 if active else 0, int(length / period + .35))
    if active and .85 <= length <= 1.8:
        count = max(count, 2)
    count = max(count, min(sum(power > .07 for _, power in audible), math.ceil(length / .35)))
    count = min(len(candidates), count)
    if not count:
        return []
    span = length / count
    bins = [[] for _ in range(count)]
    for f in candidates:
        t = f["game_seconds"]
        i = min(count - 1, int((t - begin) / span))
        midpoint = begin + (i + .5) * span
        bins[i].append((f, t, midpoint))
    chosen = []
    event_index = 0
    for bucket in bins:
        if not bucket:
            continue
        def scored(entry):
            nonlocal event_index
            f, t, midpoint = entry
            while event_index < len(audible) and audible[event_index][0] < t - .16:
                event_index += 1
            impact = 0.
            for j in range(event_index, len(audible)):
                when, power = audible[j]
                if when > t + .09:
                    break
                impact = max(impact, min(1., power / .15) * max(0., 1 - abs(t - when - .035) / .14))
            change = min(1.6, f.get("change", 0.) / max(.005, motion))
            distance = abs(t - midpoint) / span
            return change + 1.3 * impact - .8 * distance
        # Candidates are chronological. Score once per sample.
        winner = max(bucket, key=scored)[0]
        chosen.append(winner)
    return chosen


class Observation:
    """A player-visible result. The complete receipt remains usable by video.encode."""

    def __init__(self, result):
        result.raise_for_error()
        self.receipt = result
        items = result.payload["results"]
        self.capture, = (i for i in items if i["type"] in ("capture", "capture_collection"))
        c = self.capture
        self.frames = [f for f in c.get("frames", ()) if f.get("status") == "succeeded"]
        self.start = c.get("started_seconds", c["game_seconds"])
        self.end = c["game_seconds"]
        self.terminal = c if c["type"] == "capture" else c.get("terminal_frame")
        self.audio = result.artifacts[c["audio_index"]] if c.get("audio_index") is not None else None
        self._events = None

    @property
    def summary(self):
        c = self.capture
        if c["type"] == "capture":
            return dict(game_seconds=self.end, frames=1)
        timeline = [self.start, *(f["game_seconds"] for f in self.frames), self.end]
        data = dict(seconds=self.end-self.start, frames=len(self.frames), fps=1 / c["interval"],
                    missed=c.get("missed_frames", 0), failed=c.get("failed_frames", 0),
                    max_gap=max((b-a for a, b in zip(timeline, timeline[1:])), default=0),
                    paced_ticks=c.get("paced_ticks", 0), audio=bool(self.audio))
        if c.get("feedback"):
            data["feedback"] = c["feedback"]
            if "feedback_seconds" in c:
                data["feedback_seconds"] = c["feedback_seconds"] - self.start
        if self.audio:
            data["audio_delta"] = c["audio"]["duration_error_seconds"]
            data["silent_mix"] = c["audio"]["peak"] == 0
        if self.terminal is None:
            data["no_terminal_frame"] = True
        return data

    def _decision_view(self, terminal):
        # Older archives have only a small motion thumbnail. In that case,
        # as with a new visual/audio cue, preserve the original decision frame.
        if not terminal or terminal.get("preview_edge", 0) < 768:
            return False
        c = self.capture
        if (self.end-self.start < 0.7 or c.get("feedback") not in (None, "limit")
                or c.get("missed_frames") or c.get("failed_frames")
                or (c.get("audio") or {}).get("peak", 0.) >= .15):
            return False
        recent = [f.get("change", 0.) for f in self.frames if f["game_seconds"] >= self.end - .5]
        return bool(recent) and max(recent) < .11

    def images(self, *, dense=False, full=False, start=0, end=None, adaptive=False, last=False):
        """Yield (time, handle) in order. The full end frame is the default for SDK callers.
        Adaptive presentation may use a larger native preview at a quiet stop.
        last selects just the last available exposure in the requested interval.
        """

        lo = self.start + start
        hi = self.end if end is None else min(self.start + end, self.end)
        if start < 0 or hi < lo:
            raise ValueError("Choose an ordered time range inside the captured turn")
        if not dense and not last and self._events is None:
            self._events = _sound_events(self.audio, self.start)
        picked = [] if last else ([f for f in self.frames if lo <= f["game_seconds"] <= hi] if dense
                                  else _highlights(self.frames, lo, hi, self._events))
        # Preserve the frame which triggered a feedback wait even if it was
        # temporally close to a more salient selection in the same interval.
        cue = self.capture.get("feedback_seconds")
        if not dense and not last and cue is not None and lo <= cue <= hi:
            candidates = [f for f in self.frames if lo <= f["game_seconds"] <= hi]
            if candidates and not any(abs(f["game_seconds"] - cue) < .065 for f in picked):
                nearest = min(candidates, key=lambda f: abs(f["game_seconds"]-cue))
                picked = sorted([*picked, nearest], key=lambda f: f["game_seconds"])
        terminal = self.terminal if self.terminal and lo <= self.terminal["game_seconds"] <= hi else None
        if not terminal and (last or not dense):
            terminal = next((f for f in reversed(self.frames) if lo <= f["game_seconds"] <= hi), None)
        for f in picked:
            if terminal and f["game_seconds"] == terminal["game_seconds"]:
                continue
            key = "preview_index" if not full and "preview_index" in f else "artifact_index"
            yield f["game_seconds"] - self.start, self.receipt.artifacts[f[key]]
        if terminal:
            compact = (adaptive and not (full or dense or last) and terminal is self.terminal
                       and self._decision_view(terminal))
            key = "preview_index" if compact and "preview_index" in terminal else "artifact_index"
            yield terminal["game_seconds"] - self.start, self.receipt.artifacts[terminal[key]]

    def save(self, directory, *, timings=None):
        """Keep just the original media and timing for local review without playing again."""
        result = self.receipt
        folder, relative = resolve_project_relative(result.artifacts[0]._client, directory)
        folder.mkdir(parents=True, exist_ok=False)
        c = deepcopy(self.capture)
        media = []
        def keep(item, suffix):
            if item is None or "artifact_index" not in item:
                return
            handle = result.artifacts[item["artifact_index"]]
            item["artifact_index"] = len(media)
            name = str(len(media)) + suffix
            handle.materialize(relative / name, on_conflict="error")
            media.append(name)
        if c["type"] == "capture":
            keep(c, ".png")
        else:
            for chunk in c.get("chunks", ()):
                keep(chunk, ".uaiframes")
            if not c.get("chunks"):
                for f in c["frames"]:
                    keep(f, ".png")
                keep(c.get("terminal_frame"), ".png")
            keep(c.get("audio"), ".wav")
        record = dict(schema="uai.pie.observation.v1", capture=c, media=media,
                      summary=self.summary, timings=timings or {},
                      correlation=result._machine_response["correlation_id"])
        with (folder / "observation.json").open("x", encoding="utf-8") as stream:
            json.dump(record, stream, ensure_ascii=False, separators=(",", ":"))
        return relative.as_posix()

    @classmethod
    def open(cls, client, directory):
        """Reopen exported observations for review. Never submit actions or query a PIE world."""
        from .artifact import _capture_fields
        from .pie import _expand_frames
        from .result import Result
        folder, _ = resolve_project_relative(client, directory)
        with (folder / "observation.json").open(encoding="utf-8") as stream:
            data = json.load(stream)
        if data["schema"] != "uai.pie.observation.v1":
            raise ValueError("Expected a saved PIE observation")
        artifacts = []
        types = {".uaiframes": "application/octet-stream", ".wav": "audio/wav", ".png": "image/png"}
        for i, name in enumerate(data["media"]):
            suffix = Path(name).suffix
            if suffix not in types or name != str(i) + suffix or (folder / name).resolve().parent != folder:
                raise ValueError("Invalid observation media entry")
            path = folder / name
            artifacts.append(ArtifactHandle(client, locator=str(path), media_type=types[suffix],
                                            byte_count=path.stat().st_size))
        c = data["capture"]
        if c["type"] == "capture_collection":
            _expand_frames(c, artifacts)
            c.update(_capture_fields(c))
        return cls(Result({"ok": True, "correlation_id": data["correlation"], "payload": {"results": [c]}},
                          artifacts=tuple(artifacts)))
