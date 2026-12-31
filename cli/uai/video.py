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

from ._brief import _reported_payload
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


class _Review(dict):
    """Keep the full timeline accessible without printing every timestamp."""

    def __repr__(self):
        short = {k: v for k, v in self.items() if k != "times"}
        if len(self.get("pages", ())) > 1:
            short.pop("pages")
            short.update(page_count=len(self["pages"]), first_page=self["pages"][0])
        return dict.__repr__(short)


def review(source, sheet=None, *, width=160, layout=(6, 5), on_rgb=None,
           on_frame=None, crop=None):
    """Read a finished local clip in display order. No rate conversion or UE calls.

    Accept a path or a capture/encode result. Optional PNG pages contain every
    frame, in row-major order. on_frame(seconds, jpeg) streams one preview
    per display timestamp. Pages and previews use crop=(x,y,w,h) then width.
    on_rgb(seconds, rgb) receives the original uncropped uint8 image (only
    this callback needs NumPy, in a separate pass if using both). Use the sample
    clock from capture/encode instead when measuring engine or game time.
    """
    shot = source if isinstance(source, dict) else {}
    if isinstance(source, dict):
        source = source["path"]
    source = Path(source).resolve(strict=True)
    info = json.loads(_run("ffprobe", "-v", "error", "-select_streams", "v:0",
                           "-show_entries", "frame=width,height,best_effort_timestamp_time",
                           "-of", "json", source)).get("frames", [])
    if not info or any("best_effort_timestamp_time" not in f for f in info):
        raise ValueError("Expected video frames with presentation times")
    w, h = info[0]["width"], info[0]["height"]
    if any((f["width"], f["height"]) != (w, h) for f in info):
        raise ValueError("Split changes of coded frame dimensions into separate clips")
    times = tuple(float(f["best_effort_timestamp_time"]) for f in info)
    gaps = [b - a for a, b in zip(times, times[1:])]
    if min(gaps, default=0) < 0:
        raise ValueError("Video frames are not in presentation order")
    result = _Review(frames=len(times), size=(w, h), first=times[0], last=times[-1],
                     max_gap=max(gaps, default=0), times=times)
    for key in ("status", "missed_frames", "failed_frames", "duplicates", "diagnostics"):
        if key in shot:
            result[key] = shot[key]
    args = ["-nostdin", "-xerror", "-v", "error", "-n", "-noautorotate", "-i", source]
    if crop is not None:
        _check_crop(crop, w, h, 0)
    if sheet is None and on_frame is None:
        if on_rgb is not None:
            _decode_review(args, times, w, h, on_rgb)
        return result
    if type(width) is not int or width < 1:
        raise ValueError("Choose a positive preview width in pixels")
    scale = min(crop[2] if crop is not None else w, width)
    preview = _crop(crop) + f"scale={scale}:-1:flags=area,setsar=1"

    def render(outputs):
        if on_rgb is not None:
            _decode_review(outputs, times, w, h, on_rgb)
        if on_frame is not None:
            # The RGB pass, if requested, already wrote any sheet pages.
            _decode_review(args if on_rgb is not None else outputs, times, w, h, on_frame, preview)
        elif on_rgb is None:
            _run("ffmpeg", *outputs)

    if sheet is None:
        render(args)
        return result
    path = Path(sheet).absolute()
    cols, rows = layout
    if path.suffix.lower() != ".png" or any(type(v) is not int or v < 1 for v in (cols, rows)):
        raise ValueError("Choose a new PNG, a positive width and layout=(columns, rows)")
    per_page = cols * rows
    pages = _sheet_paths(path, len(times), per_page)
    grid = f"{preview},format=rgb24,tile={cols}x{rows}:padding=2:color=0x15171a"
    with _staging(path) as work:
        render([*args, "-map", "0:v:0", "-vf", grid, "-fps_mode", "passthrough", "-threads", "1",
                "-start_number", "1", work / "page-%d.png"])
        files = [work / f"page-{i+1}.png" for i in range(len(pages))]
        if not all(p.is_file() and p.stat().st_size for p in files) or (work / f"page-{len(files)+1}.png").exists():
            raise RuntimeError("Review page count differs from the clip timeline")
        for staged, page in zip(files, pages):
            _publish(staged, page)
    result.update(pages=[str(p) for p in pages], layout=(cols, rows))
    return result


def _jpeg_parts(pipe):
    # FFmpeg's multipart muxer supplies packet sizes. Searching for a JPEG
    # end marker would also match embedded thumbnails and metadata.
    boundary = pipe.readline()
    if not boundary.startswith(b"--"):
        return
    while True:
        size = None
        for line in iter(pipe.readline, b""):
            if not line.strip():
                break
            key, _, value = line.partition(b":")
            if key.lower() == b"content-length":
                size = int(value)
        if size is None:
            return
        if size <= 0:
            raise RuntimeError("Invalid preview JPEG size")
        data = pipe.read(size)
        if len(data) != size or pipe.readline().strip() or pipe.readline() != boundary:
            raise RuntimeError("Incomplete preview JPEG stream")
        yield data


def _decode_review(args, times, width, height, callback, preview=None):
    import tempfile

    exe = shutil.which("ffmpeg")
    if not exe:
        raise FileNotFoundError("Install ffmpeg on PATH for local MP4 review")
    command = [exe, *map(str, args), "-map", "0:v:0", "-fps_mode", "passthrough", "-threads", "1"]
    if preview is None:
        import numpy as np
        size = width * height * 3

        def frames(pipe):
            while True:
                buf = pipe.read(size)
                if not buf:
                    break
                if len(buf) != size:
                    raise RuntimeError("Incomplete decoded RGB frame")
                yield np.frombuffer(buf, dtype=np.uint8).reshape(height, width, 3)

        command += ["-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"]
    else:
        frames = _jpeg_parts
        # JPEGs have no clock. Give the encoder distinct ordinals even if
        # VFR display times would round to the same nominal frame number.
        # Callbacks use the original presentation times from ffprobe.
        command += ["-vf", preview + ",settb=1/1000,setpts=N", "-enc_time_base", "1:1000",
                    "-c:v", "mjpeg", "-q:v", "3", "-pix_fmt", "yuvj444p",
                    "-f", "mpjpeg", "pipe:1"]
    with tempfile.TemporaryFile() as error, subprocess.Popen(
            command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=error,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as proc:
        try:
            packets = frames(proc.stdout)
            for i, t in enumerate(times):
                frame = next(packets, None)
                if frame is None:
                    error.seek(0)
                    raise RuntimeError(f"Missing decoded frame {i}: {error.read()[-2000:].decode('utf-8', 'replace')}")
                callback(t, frame)
            if next(packets, None) is not None:
                raise RuntimeError("More decoded frames than timestamps")
            if proc.wait():
                error.seek(0)
                raise RuntimeError(f"ffmpeg failed: {error.read()[-2000:].decode('utf-8', 'replace')}")
        finally:
            if proc.poll() is None:
                proc.kill()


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


def _check_crop(box, width, height, index):
    _crop(box)
    if not width or not height or box[0]+box[2] > width or box[1]+box[3] > height:
        raise ValueError(f"Crop outside input {index}")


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
                inputs.extend(["-f", "concat", "-safe", "0", "-protocol_whitelist", "file,subfile", "-i", manifest])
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
        _publish(video, path)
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
            _check_crop(box, source["width"], source["height"], i)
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


def _receipt(result, payload=None):
    payload = _reported_payload(result, payload)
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
    if clock == "game_seconds":
        times = [f["game_seconds"] for f in frames]
    elif clock == "sequence_player":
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


def _pie_capture(payload, collection):
    """Resolve a collection by its public indices, never by traversal order."""
    groups = [r for r in payload.get("results", []) if r.get("type") == "capture_collection"]
    matches = [r for r in groups if collection is None or r.get("name") == collection]
    if len(matches) != 1:
        raise ValueError(f"Select exactly one collection= name from {[r.get('name') for r in groups]}")
    group = matches[0]
    frames = group.get("frames", [])
    # A missed tick has no image. Keep actual game time, do not fill gaps.
    images = [f for f in frames if f.get("status") == "succeeded"]
    return dict(frames=images, capture={"sampling_clock": "game_seconds"},
                game_end=group.get("game_seconds"), game_audio=group.get("audio"),
                collection=group["name"], status=group.get("status"),
                missed_frames=group.get("missed_frames", 0),
                failed_frames=group.get("failed_frames", len(frames) - len(images)))


def _image_file(image):
    source = image._absolute_path
    if getattr(image, "_offset", None) is not None and image.media_type in ("image/jpeg", "image/png"):
        return source
    if source.suffix.lower() not in (".png", ".jpg", ".jpeg", ".bmp"):
        raise ValueError("An individual capture must be an image")
    return source


def _image_url(image):
    local = _image_file(image).as_posix()
    if "\n" in local or "\r" in local:
        raise ValueError("Image paths may not contain line breaks")
    offset = getattr(image, "_offset", None)
    if offset is not None:
        return f"subfile,,start,{offset},end,{offset + image.byte_count},,:file:{local}"
    return "file:" + local


def _pie_image(receipt, frame, ordinal):
    index = frame.get("artifact_index")
    if type(index) is not int or not 0 <= index < len(receipt.artifacts):
        raise ValueError(f"PIE sample {ordinal} has no individual capture artifact")
    return receipt.artifacts[index]


_SHEET_WIDTH, _SHEET_HEIGHT, _SHEET_LIMIT = 1728, 1152, 12


def _sheet_page(images, target, crop, native_cols):
    # One decoder per image. Cells keep the original aspect, including portrait
    # captures. Letterbox rather than stretching a narrow source to fill a cell.
    n = len(images)
    if crop is not None:
        # Preserve source pixels for detail inspection, including odd coordinates.
        cols = min(n, native_cols)
        w, h = crop[2:]
        transform = _crop(crop) + "setsar=1"
    else:
        cols = min(n, math.ceil(math.sqrt(n * 0.82)))
        rows = math.ceil(n / cols)
        w, h = _SHEET_WIDTH // cols, _SHEET_HEIGHT // rows
        transform = (f"scale={w}:{h}:force_original_aspect_ratio=decrease:"
                     f"flags=lanczos,setsar=1,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:0x15171a")
    inputs, filters, layout = [], [], []
    for i, image in enumerate(images):
        inputs.extend(["-threads", "1", "-i", _image_url(image)])
        filters.append(f"[{i}:v]format=rgb24,{transform}[v{i}]")
        layout.append(f"{(i % cols) * (w+4)}_{(i // cols) * (h+4)}")
    if n > 1:
        filters.append("".join(f"[v{i}]" for i in range(n)) +
                       f"xstack=inputs={n}:layout={'|'.join(layout)}:fill=0x383a3d[out]")
    _run("ffmpeg", "-nostdin", "-v", "error", "-n", *inputs, "-filter_complex_threads", "2",
         "-filter_complex", ";".join(filters), "-map", "[out]" if n > 1 else "[v0]",
         "-frames:v", "1", "-update", "1", "-threads", "2", target)
    if not target.is_file() or not target.stat().st_size:
        raise RuntimeError("The capture sheet has no image data")


def _sheet_input(receipt, collection, crop, images, names, issues):
    payload = _reported_payload(receipt)
    groups = [g for g in payload.get("results", []) if g.get("type") == "capture_collection"
              and (collection is None or g.get("name") == collection)]
    if not groups:
        raise ValueError("PNG needs a matching PIE capture collection")
    for group in groups:
        frames = group.get("frames", [])
        before = len(images)
        for f in frames:
            if f.get("status") == "succeeded":
                if crop is not None:
                    _check_crop(crop, f.get("width"), f.get("height"), len(images))
                images.append(_pie_image(receipt, f, len(images)))
        actual = len(images) - before
        names.append((group["name"], actual))
        missed = group.get("missed_frames", 0)
        failed = max(group.get("failed_frames", 0), len(frames) - actual)
        if missed or failed or not actual or group.get("status") != "succeeded":
            issues.append(dict(collection=group["name"], status=group.get("status"),
                               missed_frames=missed, failed_frames=failed))


def _sheet_paths(path, count, per_page):
    pages = [path if not i else path.with_name(f"{path.stem}-{i+1}.png")
             for i in range(math.ceil(count / per_page))]
    for page in pages:
        if page.exists():
            raise FileExistsError(page)
    path.parent.mkdir(parents=True, exist_ok=True)
    return pages


def _sheets(receipt, destination, collection, crop):
    # A capture's artifact index is local to its result, even if several runs
    # use the same collection names. Resolve handles before combining pages.
    batch = isinstance(receipt, (list, tuple))
    images, names, issues, counts = [], [], [], []
    for index, item in enumerate(receipt if batch else (receipt,)):
        start, prior = len(names), len(issues)
        _sheet_input(item, collection, crop, images, names, issues)
        counts.append(len(names) - start)
        if batch:
            for issue in issues[prior:]:
                issue["receipt_index"] = index
    if not images:
        raise ValueError(f"No successful individual images: {issues}")
    path, _ = resolve_project_relative(images[0]._client, destination)
    native_cols = None
    per_page = _SHEET_LIMIT
    if crop is not None:
        native_cols = max(1, (_SHEET_WIDTH + 4) // (crop[2] + 4))
        native_rows = max(1, (_SHEET_HEIGHT + 4) // (crop[3] + 4))
        per_page = min(per_page, native_cols * native_rows)
    pages = _sheet_paths(path, len(images), per_page)
    with _staging(path) as work:
        for i, page in enumerate(pages):
            _sheet_page(images[per_page*i:per_page*(i+1)], work / page.name, crop, native_cols)
        for page in pages:
            _publish(work / page.name, page)
    result = dict(path=str(path), pages=list(map(str, pages)), frames=len(images), collections=names, issues=issues)
    if batch:
        result["collections_per_receipt"] = counts
    return result


def _publish(staged, path):
    if os.name == "nt":
        staged.rename(path)  # Windows rename never replaces a concurrent output.
    else:
        os.link(staged, path)


def encode(receipt, destination, *, audio_receipt=None, speed=1.0, crop=None, repeat=1, collection=None,
           on_frame=None):
    """MP4 for motion or PNG sheets from one or more PIE results. PNG crops retain native pixels."""
    if type(repeat) is not int or repeat < 1:
        raise ValueError("repeat must be a positive integer")
    if repeat > 1 and audio_receipt is not None:
        raise ValueError("repeat is for silent image cycles. Encode synced audio with repeat=1.")
    if Path(destination).suffix.lower() == ".png":
        if audio_receipt is not None or speed != 1 or repeat != 1 or on_frame is not None:
            raise ValueError("Use MP4 for audio, retiming, repeats or on_frame")
        return _sheets(receipt, destination, collection, crop)
    receipt.raise_for_error()
    payload = receipt.payload
    if collection is not None or "execution" in (payload or {}):
        _reported_payload(receipt, payload)
        if audio_receipt is not None:
            raise ValueError("PIE game time is not a live audio clock")
        data = _pie_capture(payload, collection)
        if repeat > 1 and data.get("game_audio") is not None:
            raise ValueError("Record with audio=False for a silent loop, or encode the game mix with repeat=1.")
        if len(data["frames"]) < 2 or not receipt.artifacts:
            raise ValueError("Need at least two observed PIE frames with individual images")
        path, _ = resolve_project_relative(receipt.artifacts[0]._client, destination)
        result = _encode_frames(receipt, data, _output(path), None, speed, crop, repeat, on_frame)
        return dict(result, **{k: data[k] for k in ("collection", "status", "missed_frames", "failed_frames")})
    data = _receipt(receipt, payload)
    path, _ = resolve_project_relative(receipt.primary_artifact._client, destination)
    return _encode_frames(receipt, data, _output(path), audio_receipt, speed, crop, repeat, on_frame)


def _frame_input(receipt, data, speed, repeat, realtime, on_frame=None):
    clock, samples = _samples(data, realtime)
    t0 = samples[0][0]
    us = [round((t-t0)*1_000_000/speed) for t, _ in samples]
    gaps = [b-a for a,b in zip(us, us[1:])]
    if min(gaps) < 1:
        raise ValueError("Distinct exposures collapse at microsecond precision")
    tail = round(statistics.median(gaps))
    # Game clips have a measured stop. A still on the exact boundary needs
    # a positive final sample duration, not an invented exposure interval.
    if clock == "game_seconds" and data.get("game_end") is not None:
        past_last = data["game_end"] - samples[-1][0]
        if not math.isfinite(past_last) or past_last < -1e-6:
            raise ValueError("PIE collection ended before the last presented image")
        tail = max(1, round(past_last * 1e6 / speed))
    timing = {}
    rows = ["ffconcat version 1.0"]
    extra = receipt.additional_artifacts
    primary = receipt.primary_artifact
    for i, (timestamp, frame) in enumerate(samples):
        if clock == "game_seconds":
            image = _pie_image(receipt, frame, i)
        elif frame.get("uses_primary_artifact"):
            image = primary
        else:
            index = frame.get("raw_artifact_index")
            if type(index) is not int or not 0 <= index < len(extra):
                raise ValueError(f"Sample {i} has no individual image. Capture with write_individual_frames enabled.")
            image = extra[index]
        local = _image_url(image)
        if on_frame is not None:
            on_frame(timestamp, image.read_bytes() if getattr(image, "_offset", None) is not None
                     else _image_file(image).read_bytes())
        escaped = local.replace("'", "'\\''")
        rows += [f"file '{escaped}'", "option framerate 1000000"]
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


def _encode_frames(receipt, data, path, audio_receipt, speed, crop, repeat=1, on_frame=None):
    speed = _seconds(speed)
    rows, clock, samples, us, gaps, tail, timing = _frame_input(
        receipt, data, speed, repeat, audio_receipt is not None, on_frame)
    t0 = samples[0][0]
    args = []
    game_audio = data.get("game_audio")
    if game_audio is not None:
        if (clock != "game_seconds" or game_audio.get("clock") != clock
                or game_audio.get("source") != "pie_master_submix"
                or abs(game_audio["ended_seconds"] - data["game_end"]) > 1e-6):
            raise ValueError("Game audio must belong to this PIE interval")
        rate = game_audio["sample_rate_hz"]
        index = game_audio.get("artifact_index")
        if type(index) is not int or not 0 <= index < len(receipt.artifacts):
            raise ValueError("Missing PIE audio artifact")
        wav = receipt.artifacts[index]._absolute_path
        offset = round((t0 - game_audio["started_seconds"]) * rate)
        length = round((game_audio["ended_seconds"] - t0) * rate)
        available = game_audio["sample_frames"] - offset
        if (wav.suffix.lower() != ".wav" or offset < 0 or min(length, available) <= 0
                or abs(available - length) > game_audio["max_buffer_frames"] + 1):
            raise ValueError("The PIE mix does not cover this capture within one device buffer")
        end = offset + min(length, available)
        args += ["-i", wav, "-map", "1:a:0", "-af",
                 f"atrim=start_sample={offset}:end_sample={end},asetpts=PTS-STARTPTS,{_tempo(speed)}"]
        timing.update(audio_offset_samples=offset, sample_rate_hz=rate, audio_samples=end-offset,
                      peak=game_audio["peak"], duration_error_seconds=game_audio["duration_error_seconds"])
    elif audio_receipt is not None:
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
    result = _movie(path, args, audio_receipt is not None or game_audio is not None,
                    expected_pts=[t/1e6 for t in us],
                    frame_manifest=rows)
    return dict(result, clock=clock, first=t0, last=samples[-1][0], speed=speed,
                duplicates=len(data["frames"])-len(samples), max_gap=max(gaps)*speed/1e6, **timing)


def _view_vector(items, name):
    if (not isinstance(items, (list, tuple)) or len(items) != 3
            or not all(type(n) in (int, float) and math.isfinite(n) for n in items)):
        raise ValueError(f"{name} needs three finite numbers")
    return list(items)


def _view_rotation(angles):
    # UE FRotator (pitch, yaw, roll), in degrees, to quaternion XYZW.
    p, y, r = (math.radians(n) / 2 for n in _view_vector(angles, "rotation_degrees"))
    sp, sy, sr = map(math.sin, (p, y, r))
    cp, cy, cr = map(math.cos, (p, y, r))
    return [cr*sp*sy - sr*cp*cy, -cr*sp*cy - sr*cp*sy,
            cr*cp*sy - sr*sp*cy, cr*cp*cy + sr*sp*sy]


def _view_patch(snapshot, *, location_cm=None, rotation_degrees=None, look_at_cm=None,
                game_view=None, fov_degrees=None, view_mode=None):
    patch = {k: v for k, v in (("game_view", game_view), ("fov_degrees", fov_degrees),
                                ("view_mode", view_mode)) if v is not None}
    if location_cm is not None or rotation_degrees is not None or look_at_cm is not None:
        tr = dict(snapshot["camera"]["camera_transform"])
        values = list(tr["components"])
        if location_cm is not None:
            values[:3] = _view_vector(location_cm, "location_cm")
        if look_at_cm is not None:
            if rotation_degrees is not None:
                raise ValueError("Choose look_at_cm or rotation_degrees")
            x, y, z = (a-b for a, b in zip(_view_vector(look_at_cm, "look_at_cm"), values[:3]))
            if not (x or y or z):
                raise ValueError("look_at_cm coincides with the camera")
            rotation_degrees = (math.degrees(math.atan2(z, math.hypot(x, y))),
                                math.degrees(math.atan2(y, x)), 0)
        if rotation_degrees is not None:
            values[3:7] = _view_rotation(rotation_degrees)
        patch.update(camera_transform={**tr, "components": values}, camera_transform_mode="absolute")
    return patch


def _verified_view(result, action):
    from ._brief import brief
    data = result.raise_for_error().payload
    outcome = data.get("projection", {}).get("payload", {})
    if (outcome.get("status") != "verified" or outcome.get("effect_outcome") != "complete"
            or data.get("warnings") or result.diagnostics):
        raise RuntimeError(f"Viewport {action}: {brief(result)}")


@contextmanager
def _temporary_view(client, view):
    if view is None:
        yield
        return
    instances = _reported_payload(client.viewport.instance_list())["instances"]
    selected = [item for item in instances if item.get("capture_active")]
    if len(selected) != 1:
        raise ValueError(f"Expected one active level capture viewport, got {instances}")
    ref = selected[0]["viewport_ref"]
    snapshot = _reported_payload(client.viewport.state_read(ref, context={}))
    patch = _view_patch(snapshot, **view)
    if not patch:
        yield
        return
    try:
        _verified_view(client.viewport.state_update(ref, input={"state_patch": patch}, context={}), "update")
        yield
    finally:
        _verified_view(client.viewport.state_restore(ref, input={"snapshot": snapshot}, context={}), "restore")


class _StillCapture(dict):
    """Print a short view. Field access and JSON retain the full response."""

    def __repr__(self):
        from ._brief import _preview_still_view
        return dict.__repr__(_preview_still_view(self))


def capture(client, destination, *, subject_ref=_VIEW, policy_id=None, parameters=None,
            audio_seconds=None, submix=_MASTER, speed=1.0, crop=None, timeout=None, on_frame=None,
            view=None):
    """Capture a new project-relative MP4 or PNG. Set view for a temporary level camera.

    view accepts location_cm, look_at_cm or rotation_degrees (pitch, yaw, roll),
    fov_degrees, game_view and view_mode. Camera state is restored on exit.
    The optional live recording starts first. First/last times are pre-retime.
    on_frame(time_seconds, encoded_image_bytes) observes original sequence frames.
    """
    path, relative = resolve_project_relative(client, destination)
    still = path.suffix.lower() == ".png"
    if still:
        if path.exists():
            raise FileExistsError(path)
        if audio_seconds is not None or speed != 1.0 or crop is not None or on_frame is not None:
            raise ValueError("PNG stills do not take MP4 recording or retiming options")
    else:
        path = _output(path)
        _seconds(speed)
        _crop(crop)
    if view is not None and (subject_ref != _VIEW or policy_id == _SEQUENCE):
        raise ValueError("view controls the active level viewport only")
    params = dict(parameters or {})
    if not still:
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
    request = dict(subject_ref=subject_ref, parameters=params)
    if policy_id is not None:
        request["policy_id"] = policy_id
    with _temporary_view(client, view):
        receipt, data, audio = _capture_receipts(client, request, audio_seconds, submix, timeout)
    if still:
        from ._brief import _viewport_capture
        image = receipt.primary_artifact
        if not image or image.media_type != "image/png" or "frames" in data:
            raise ValueError("Use a single PNG policy for .png or a sequence policy for .mp4")
        image.materialize(relative, on_conflict="error")
        summary = _viewport_capture(receipt.payload)
        result = dict(path=str(path), size=(data.get("width"), data.get("height")),
                      capture=summary["capture"] if summary.keys() == {
                          "capture", "cleanup_complete", "lifecycle_status", "retry_safe"} else summary)
        if receipt.diagnostics:
            result["diagnostics"] = receipt.diagnostics
        return _StillCapture(result)
    return _encode_frames(receipt, data, path, audio, speed, crop, on_frame=on_frame)


def _capture_receipts(client, request, audio_seconds, submix, timeout):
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
        started = client.capture.image_execute(**request)
        started.raise_for_error()
        images = started.operation
        if images is not None:
            operations.append(images)
            receipt = images.finish(timeout=timeout)
        else:
            receipt = started
        data = _receipt(receipt)
        audio = sound.finish(timeout=timeout) if audio_seconds is not None else None
        return receipt, data, audio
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
