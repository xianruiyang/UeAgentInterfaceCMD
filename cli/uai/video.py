"""Local video delivery from public capture receipts. No UE or FFmpeg I/O at import."""
from __future__ import annotations

import json
import heapq
import math
import os
import re
import shutil
import statistics
import subprocess
import secrets
from contextlib import contextmanager
from pathlib import Path

from .local_paths import resolve_project_relative

_VIEW = "capture-subject:viewport:active"
_SEQUENCE = "policy:image-capture:level-sequence/v1"
_MASTER = "media-source:audio-submix:master"


def _run(tool, *args):
    exe = shutil.which(tool)
    if not exe:
        raise FileNotFoundError(f"Install {tool} on PATH for local MP4 delivery")
    proc = subprocess.run([exe, *map(str, args)], stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8",
                          errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if proc.returncode:
        raise RuntimeError(f"{tool} failed ({proc.returncode}): {proc.stderr[-2000:]}")
    return proc.stdout


def probe(source):
    """Read local stream metadata, without decoding the full clip."""
    return json.loads(_run("ffprobe", "-v", "error", "-of", "json", "-show_entries",
                           "format=duration,start_time:stream=codec_type,codec_name,width,height,"
                           "start_time,duration,avg_frame_rate,nb_frames,sample_rate,channels",
                           Path(source).resolve(strict=True)))


def transitions(source, *, limit=6, duration=None):
    """Rank picture changes for visual review. Decode in presentation order without rate conversion."""
    end = [] if duration is None else ["-t", str(_seconds(duration))]
    log = _run("ffmpeg", "-v", "error", *end, "-i", Path(source).resolve(strict=True),
               "-map", "0:v:0", "-an", "-vf", "scale=160:-2:flags=area,format=yuv420p,"
               "scdet,metadata=mode=print:key=lavfi.scd.score:file=-", "-f", "null", "-")
    rows = re.finditer(r"frame:(\d+)[^\n]*pts_time:([-+.0-9eE]+)[^\n]*\nlavfi\.scd\.score=([.0-9]+)", log)
    scores = ((int(i), float(t), float(s)) for i, t, s in (m.groups() for m in rows))
    changes = heapq.nlargest(limit, (r for r in scores if r[0] and r[2] > 0), key=lambda r: r[2])
    return [dict(frame=i, time_s=t, score=s) for i, t, s in sorted(changes)]


def _output(destination):
    path = Path(destination).absolute()
    if path.suffix.lower() != ".mp4":
        raise ValueError("Use an .mp4 destination")
    if path.exists():
        raise FileExistsError(path)
    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            raise FileNotFoundError(f"Install {tool} on PATH for local MP4 delivery")
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _seconds(value, *, zero=False):
    value = float(value)
    if not math.isfinite(value) or value < 0 or (not zero and not value):
        raise ValueError("Expected a finite positive value" if not zero else "Expected a finite nonnegative value")
    return value


def _tempo(speed):
    # atempo above 2 may drop samples. Chain bounded factors for slow and fast review.
    parts = []
    while speed < .5 or speed > 2:
        step = .5 if speed < .5 else 2
        parts.append(f"atempo={step}")
        speed /= step
    if speed != 1:
        parts.append(f"atempo={speed:.12g}")
    return ",".join(parts) or "anull"


def _crop(box):
    if box is None:
        return ""
    x, y, w, h = box
    if any(type(n) is not int for n in box) or min(x, y) < 0 or min(w, h) < 1:
        raise ValueError("crop is (left, top, width, height) in source pixels")
    return f"crop={w}:{h}:{x}:{y}:exact=1,"


@contextmanager
def _staging(path):
    # Inherit workspace ACLs on Windows. A mode-0700 temporary directory can lock
    # the sandbox token out of its own files. No nested or user-supplied paths.
    work = path.parent / (".uai-video-" + secrets.token_hex(6))
    work.mkdir(mode=0o777 if os.name == "nt" else 0o700)
    failure = None
    try:
        yield work
    except BaseException as error:
        failure = error
        raise
    finally:
        # Preserve the encoder error if a staging file is still locked.
        first_error = None
        try:
            for item in work.iterdir():
                try:
                    item.unlink(missing_ok=True)
                except OSError as error:
                    first_error = first_error or error
            work.rmdir()
        except OSError as error:
            first_error = first_error or error
        if first_error is not None:
            if failure is None:
                raise first_error
            if hasattr(failure, "add_note"):
                failure.add_note(f"Video staging cleanup incomplete at {work}: {first_error}")
            else:
                raise RuntimeError(f"{failure}; staging cleanup incomplete at {work}: {first_error}") from failure


def _movie(path, args, want_audio, *, expected_pts=None, frame_manifest=None):
    # Publish only a verified file. Keep the manifest and encoded output together.
    with _staging(path) as work:
        video = Path(work) / "out.mp4"
        if frame_manifest is not None:
            inputs = []
            manifests = [frame_manifest] if isinstance(frame_manifest, str) else frame_manifest
            for i, rows in enumerate(manifests):
                manifest = work / f"frames{i}.ffconcat"
                manifest.write_text(rows, encoding="utf-8")
                inputs.extend(["-f", "concat", "-safe", "0", "-protocol_whitelist", "file", "-i", manifest])
            args = [*inputs, *args]
        _run("ffmpeg", "-nostdin", "-v", "error", "-n", *args,
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-pix_fmt", "yuv420p",
             "-bf", "0", "-fps_mode", "passthrough", "-enc_time_base:v", "1:1000000",
             "-video_track_timescale", "1000000", "-movflags", "+faststart",
             *(["-c:a", "aac", "-b:a", "192k"] if want_audio else ["-an"]), video)
        info = probe(video)
        streams = {s["codec_type"]: s for s in info["streams"]}
        if "video" not in streams or ("audio" in streams) != want_audio:
            raise RuntimeError(f"Unexpected encoded streams: {info}")
        if expected_pts is not None:
            actual = [float(x) for x in _run("ffprobe", "-v", "error", "-select_streams", "v:0",
                      "-show_entries", "packet=pts_time", "-of", "csv=p=0", video).splitlines()]
            if len(actual) != len(expected_pts) or any(abs(a-b) > 2e-6 for a,b in zip(actual, expected_pts)):
                raise RuntimeError("MP4 presentation times differ from the measured capture")
        if os.name == "nt":
            video.rename(path)  # Windows rename never replaces a concurrent output.
        else:
            os.link(video, path)
    stream = streams["video"]
    return dict(path=str(path), frames=int(stream.get("nb_frames", 0)), seconds=float(stream["duration"]),
                size=(stream["width"], stream["height"]), audio=want_audio)


def _seek(file, start, origin):
    # A cut can fall between exposures. Seek back to the frame actually displayed
    # at the cut, retaining the fractional offset to the next exposure.
    if not start:
        return 0.0
    instant = start + origin
    pts = _run("ffprobe", "-v", "error", "-select_streams", "v:0", "-read_intervals",
               f"{instant:.6f}%{instant+1:.6f}", "-show_entries", "packet=pts_time",
               "-of", "csv=p=0", file)
    values = [float(s.split(",")[0])-origin for s in pts.splitlines() if s and not s.startswith("N/A")]
    before = max((t for t in values if t <= start+1e-6), default=None)
    if before is None:
        raise ValueError(f"No video frame covering {start}s in {file}")
    return max(0, before-0.000001)


def compare(inputs, destination, *, starts=None, duration=None, crops=None, height=None,
            speed=1.0, audio=None):
    """Line up source start times, play a common duration side by side. One input makes a cut.

    Paths here are local. starts and duration are seconds before retiming. audio is a single
    zero-based input index or None for mute. No optical flow, warping or audio mixing.
    """
    path = _output(destination)
    speed = _seconds(speed)
    files = [Path(p).resolve(strict=True) for p in inputs]
    count = len(files)
    starts = [0] * count if starts is None else starts
    crops = [None] * count if crops is None else crops
    if not count or len(starts) != count or len(crops) != count:
        raise ValueError("Provide one start and one optional crop per input")
    if audio is not None and (type(audio) is not int or audio not in range(count)):
        raise ValueError("Select one audio source by input index")
    args, sizes, spans, offsets = [], [], [], []
    for i, file in enumerate(files):
        info = probe(file)
        streams = info["streams"]
        source = next((s for s in streams if s["codec_type"] == "video"), None)
        if not source or (audio == i and not any(s["codec_type"] == "audio" for s in streams)):
            raise ValueError(f"Missing requested video or audio stream in {file}")
        box = crops[i]
        if box is not None:
            _crop(box)
            if box[0]+box[2] > source["width"] or box[1]+box[3] > source["height"]:
                raise ValueError(f"Crop outside input {i}")
        sizes.append(box[3] if box else source["height"])
        start = _seconds(starts[i], zero=True)
        if "duration" in source:
            spans.append(float(source["duration"]) - start)
        seek = _seek(file, start, float(info["format"].get("start_time", 0)))
        offsets.append(start-seek)
        args += ["-ss", f"{seek:.6f}", "-i", file]
    if duration is not None:
        spans.append(_seconds(duration))
    if spans:
        end = round(_seconds(min(spans)) * 1e6 / speed)
        args += ["-t", f"{end/1e6:.6f}", "-bsf:v",
                 f"setts=duration='if(gt(NEXT_PTS,PTS),min(NEXT_PTS-PTS,{end}-PTS),{end}-PTS)'"]
    h = min(sizes) if height is None else int(_seconds(height))
    h += h % 2
    if h < 2:
        raise ValueError("Output height must be positive")
    filters = [f"[{i}:v:0]{_crop(box)}scale=-2:{h},setsar=1,settb=AVTB,"
               f"setpts='max(0,PTS-{round(offsets[i]*1e6)})/{speed:.12g}'[v{i}]"
               for i, box in enumerate(crops)]
    video = "[v0]"
    if count > 1:
        filters.append("".join(f"[v{i}]" for i in range(count)) + f"hstack=inputs={count}:shortest=1[out]")
        video = "[out]"
    args += ["-filter_complex", ";".join(filters), "-map", video]
    if audio is not None:
        cut = offsets[audio]
        args += ["-map", f"{audio}:a:0", "-af", f"atrim=start={cut:.9f},"
                 f"asetpts=PTS-STARTPTS+(STARTPTS-{cut:.9f}/TB)/{speed:.12g},{_tempo(speed)}"]
    return _movie(path, args, audio is not None)


def _receipt(result):
    result.raise_for_error()
    payload = result.payload
    if payload.get("lifecycle_status") != "native_exited_success" or not payload.get("cleanup_complete"):
        raise RuntimeError(payload.get("error_code") or payload.get("lifecycle_status") or "Capture still pending")
    return payload["latest_signal"]["payload"]["capture_receipt"]


def _samples(data, realtime):
    frames = data.get("frames", [])
    meta = data.get("capture", {})
    clock = meta.get("sampling_clock")
    if data.get("policy_id") == _SEQUENCE:
        clock = "sequence_player"
    if realtime and clock not in ("engine_frame", "realtime_clock", "native_continuous_playback"):
        raise ValueError("Live submix requires continuous playback or realtime capture, not timeline seeks")
    if clock == "sequence_player":
        times = [f["actual_time_seconds"] for f in frames]
    elif not realtime and clock in ("native_timeline", "native_continuous_playback"):
        states = [f["preview_state"] for f in frames]
        key = next((k for k in ("simulation_age_seconds", "local_time_seconds", "time_seconds")
                    if all(isinstance(s.get(k), (int, float)) for s in states)), None)
        if not key:
            raise ValueError("No common actual playback time. Requested frames are not a clock.")
        times = [s[key] for s in states]
        clock = key
    else:
        times = [f["sample_time_seconds"] for f in frames]
        clock = "sample_time_seconds"
    samples = []
    for t, frame in zip(times, frames):
        if not math.isfinite(t) or (samples and t < samples[-1][0]):
            raise ValueError("Non-monotone capture. Split at playback resets before encoding.")
        if not samples or t > samples[-1][0]:
            samples.append((t, frame))
    if len(samples) < 2:
        raise ValueError("Need at least two distinct observed times with individual frames")
    return clock, samples


def encode(receipt, destination, *, audio_receipt=None, speed=1.0, crop=None, repeat=1):
    """Encode measured frame times. For silent loops supply one cycle without its duplicate endpoint."""
    if type(repeat) is not int or repeat < 1:
        raise ValueError("repeat must be a positive integer")
    if repeat > 1 and audio_receipt is not None:
        raise ValueError("repeat is for silent image cycles. Encode synced audio with repeat=1.")
    data = _receipt(receipt)
    path, _ = resolve_project_relative(receipt.primary_artifact._client, destination)
    return _encode_frames(receipt, data, _output(path), audio_receipt, speed, crop, repeat)


def _frame_input(receipt, data, speed, repeat, realtime):
    clock, samples = _samples(data, realtime)
    t0 = samples[0][0]
    us = [round((t-t0)*1_000_000/speed) for t, _ in samples]
    gaps = [b-a for a,b in zip(us, us[1:])]
    if min(gaps) < 1:
        raise ValueError("Distinct exposures collapse at microsecond precision")
    tail = round(statistics.median(gaps))
    timing = {}
    rows = ["ffconcat version 1.0"]
    extra = receipt.additional_artifacts
    primary = receipt.primary_artifact
    for i, (_, frame) in enumerate(samples):
        if frame.get("uses_primary_artifact"):
            image = primary
        else:
            index = frame.get("raw_artifact_index")
            if type(index) is not int or not 0 <= index < len(extra):
                raise ValueError(f"Sample {i} has no individual image. Capture with write_individual_frames enabled.")
            image = extra[index]
        source = image._absolute_path
        if source.suffix.lower() not in (".png", ".jpg", ".jpeg", ".bmp"):
            raise ValueError("An individual capture must be an image")
        # Use a quoted local URL in the concat demuxer. No per-frame hardlinks or
        # cross-volume copies. Newlines cannot be represented in a manifest row.
        local = source.as_posix()
        if "\n" in local or "\r" in local:
            raise ValueError(f"Sample {i} has a line break in its image path")
        escaped = local.replace("'", "'\\''")
        rows += [f"file 'file:{escaped}'", "option framerate 1000000"]
        if i < len(gaps):
            rows.append(f"duration {gaps[i]/1e6:.6f}")
    if repeat > 1:
        # Keep one measured time base per cycle, including its final exposure.
        # Reuse local references without copying images or sampling UE again.
        period = us[-1] + tail
        rows.extend(([f"duration {tail/1e6:.6f}"] + rows[1:]) * (repeat - 1))
        us = [cycle * period + t for cycle in range(repeat) for t in us]
        timing.update(repeat=repeat, cycle_seconds=period / 1e6, source_frames=len(samples))
    return "\n".join(rows)+"\n", clock, samples, us, gaps, tail, timing


def encode_views(receipts, destination, *, speed=1.0, repeat=1):
    """Join synchronous, equal-height silent views. Encode from UE frames without intermediate videos."""
    receipts = list(receipts)
    if not receipts or type(repeat) is not int or repeat < 1:
        raise ValueError("Provide camera captures and a positive integer repeat")
    if len(receipts) == 1:
        return encode(receipts[0], destination, speed=speed, repeat=repeat)
    speed = _seconds(speed)
    path, _ = resolve_project_relative(receipts[0].primary_artifact._client, destination)
    manifests = []
    for item in receipts:
        data = _receipt(item)
        rows, clock, samples, us, gaps, tail, timing = _frame_input(item, data, speed, repeat, False)
        grid = (clock, round(samples[0][0]*1e6), us, tail, data.get("height"))
        if manifests and grid != first:
            raise ValueError("Use equal-height views on the same observed playback grid")
        first = grid
        manifests.append(rows)
    count = len(manifests)
    inputs = "".join(f"[{i}:v]" for i in range(count))
    args = ["-filter_complex", f"{inputs}hstack=inputs={count},pad=ceil(iw/2)*2:ceil(ih/2)*2[v]",
            "-map", "[v]", "-bsf:v", f"setts=duration='if(eq(N,{len(us)-1}),{tail},DURATION)'"]
    result = _movie(_output(path), args, False, expected_pts=[t/1e6 for t in us], frame_manifest=manifests)
    return dict(result, clock=clock, first=samples[0][0], last=samples[-1][0], speed=speed,
                views=count, max_gap=max(gaps)*speed/1e6, **timing)


def _encode_frames(receipt, data, path, audio_receipt, speed, crop, repeat=1):
    speed = _seconds(speed)
    rows, clock, samples, us, gaps, tail, timing = _frame_input(receipt, data, speed, repeat, audio_receipt is not None)
    t0 = samples[0][0]
    args = []
    if audio_receipt is not None:
        sound = _receipt(audio_receipt)
        meta = data["capture"]
        if not meta.get("clock_instance") or sound.get("clock_instance") != meta["clock_instance"]:
            raise ValueError("Cannot align captures without the same UE clock instance")
        rate = sound["sample_rate_hz"]
        offset = round((meta["sampling_start_seconds"] + t0 - sound["first_callback_seconds"]) * rate)
        available = sound["sample_frames"] - offset
        if offset < 0 or available < math.ceil((samples[-1][0] - t0) * rate):
            raise ValueError(f"Submix does not cover the frame window: offset={offset}, available={available} samples")
        end = min(sound["sample_frames"], offset + round((us[-1]+tail)*speed*rate/1e6))
        args += ["-i", audio_receipt.primary_artifact._absolute_path, "-map", "1:a:0", "-af",
                 f"atrim=start_sample={offset}:end_sample={end},asetpts=PTS-STARTPTS,{_tempo(speed)}"]
        timing = dict(audio_offset_samples=offset, sample_rate_hz=rate, audio_samples=end-offset,
                      max_callback_error_seconds=sound["max_callback_error_seconds"],
                      max_buffer_frames=sound["max_buffer_frames"])
    args += ["-map", "0:v:0", "-vf", _crop(crop)+"pad=ceil(iw/2)*2:ceil(ih/2)*2",
             "-bsf:v", f"setts=duration='if(eq(N,{len(us)-1}),{tail},DURATION)'"]
    result = _movie(path, args, audio_receipt is not None, expected_pts=[t/1e6 for t in us],
                    frame_manifest=rows)
    return dict(result, clock=clock, first=t0, last=samples[-1][0], speed=speed,
                duplicates=len(data["frames"])-len(samples), max_gap=max(gaps)*speed/1e6, **timing)


def capture(client, destination, *, subject_ref=_VIEW, policy_id=None, parameters=None,
            audio_seconds=None, submix=_MASTER, speed=1.0, crop=None, timeout=None):
    """Capture through existing operations. Output is a new project-relative MP4.

    The optional live recording starts first. Allow time for UE warmup and readback.
    The returned first/last times are pre-retime. Failed operations aren't resubmitted.
    """
    path, _ = resolve_project_relative(client, destination)
    path = _output(path)
    _seconds(speed)
    _crop(crop)
    params = dict(parameters or {})
    if subject_ref == _VIEW and not policy_id:
        policy_id = "policy:image-capture:viewport-sequence/v1"
    if policy_id == _SEQUENCE:
        if audio_seconds is not None:
            raise ValueError("A frame-stepped Level Sequence has no realtime audio clock")
        params.setdefault("create_frame_sheet", False)
        params["write_individual_frames"] = True
    elif subject_ref == _VIEW:
        params.setdefault("frame_count", 24)
    else:
        params.setdefault("mode", "sequence")
    operations = []
    try:
        if audio_seconds is not None:
            recording = client.capture.media_execute(subject_ref=submix,
                        policy_id="policy:media-recording:submix-wav/v1",
                        parameters={"expected_duration": _seconds(audio_seconds)})
            recording.raise_for_error()
            sound = recording.operation
            operations.append(sound)
            sound.resume().raise_for_error()
        request = dict(subject_ref=subject_ref, parameters=params)
        if policy_id is not None:
            request["policy_id"] = policy_id
        started = client.capture.image_execute(**request)
        started.raise_for_error()
        images = started.operation
        operations.append(images)
        receipt = images.finish(timeout=timeout)
        data = _receipt(receipt)
        audio = sound.finish(timeout=timeout) if audio_seconds is not None else None
        return _encode_frames(receipt, data, path, audio, speed, crop)
    except BaseException as error:
        pending = []
        for op in reversed(operations):
            if not op.released:
                try:
                    status = op.status()
                    status.raise_for_error()
                    if not status.payload.get("terminal"):
                        op.cancel("Local video capture interrupted").raise_for_error()
                    op.finish(timeout=timeout).raise_for_error()
                    if not op.released:
                        pending.append(str(op))
                except Exception as cleanup:
                    pending.append(f"{op}: {cleanup}")
        if pending:
            raise RuntimeError(f"{error}; cleanup pending for {pending}") from error
        raise
