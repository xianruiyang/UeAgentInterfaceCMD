"""Host adapter for PIE decision turns. Media goes to host renderers, not text context."""

from __future__ import annotations

import base64
import hashlib
from datetime import datetime, timezone
import json
import logging
import sys
import time
import uuid

from . import connect_project
from .local_paths import resolve_project_relative
from .pie_observation import Observation


_PAGE_SIZE = 960000


class _Measurements(logging.Handler):
    """Aggregate public SDK timings without logging inputs, URLs, or response bodies."""

    def __init__(self):
        super().__init__()
        self.values = dict(exchanges=0, transport=0.)

    def emit(self, record):
        if record.msg.startswith("uai http exchange total="):
            self.values["exchanges"] += 1
            self.values["transport"] += record.args[0]
        elif record.msg.startswith("uai operation wait total="):
            self.values["wait"] = dict(zip(("total", "resume", "status", "receipt", "sleep", "count"),
                                           record.args))


def _part(session, part):
    if isinstance(part, dict):
        return part
    if not isinstance(part, list) or len(part) not in (2, 3):
        raise ValueError("Expected [keys, game_ms, optional_look_delta] or a player input step")
    keys = part[0] or []
    if isinstance(keys, str):
        keys = keys.split("+")
    return session.part(keys, part[1], look=part[2] if len(part) == 3 else None)


def _url(handle, mime):
    return "data:" + mime + ";base64," + base64.b64encode(handle.read_bytes()).decode("ascii")


def _listening_url(track, room, opts, status):
    """Fit the entire mix in the host preview where possible. The saved WAV is untouched."""
    if (opts.get("original") or opts.get("dense") or room <= 0 or not track.byte_count or
            4 * ((track.byte_count + 2) // 3) <= room):
        return _url(track, "audio/wav")
    import io
    import shutil
    import subprocess
    import wave
    exe = shutil.which("ffmpeg")
    if exe:
        try:
            with wave.open(str(track._absolute_path), "rb") as source:
                channels = source.getnchannels()
                hz = source.getframerate()
                duration = source.getnframes() / hz
            rate = next((r for r in (32000, 24000, 16000) if r < hz
                         and (duration * r * channels * 2 + 128) * 4 / 3 <= room), None)
            if rate:
                converted = subprocess.run(
                    [exe, "-nostdin", "-v", "error", "-f", "wav", "-i", str(track._absolute_path),
                     "-ar", str(rate), "-f", "s16le", "pipe:1"],
                    capture_output=True, timeout=3, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                pcm = converted.stdout
                if (not converted.returncode and pcm and len(pcm) % (channels * 2) == 0
                        and abs(len(pcm) / (channels * 2) - duration * rate) <= 1):
                    stream = io.BytesIO()
                    with wave.open(stream, "wb") as dest:
                        dest.setparams((channels, 2, rate, 0, "NONE", "not compressed"))
                        dest.writeframes(pcm)
                    status["preview_hz"] = rate
                    return "data:audio/wav;base64," + base64.b64encode(stream.getvalue()).decode("ascii")
        except (OSError, wave.Error, subprocess.TimeoutExpired):
            pass  # An unavailable preview converter leaves original, paged delivery intact.
    return _url(track, "audio/wav")


def _detail_url(handle, region, capture):
    """Local, pixel-exact review of one archived exposure. No remote call or resizing."""
    import shutil
    import subprocess
    from .video import _check_crop, _crop
    size = capture.get("size") or ()
    frame = capture.get("terminal_frame") or capture
    w, h = frame.get("width"), frame.get("height")
    if not w and isinstance(size, (list, tuple)) and len(size) == 2:
        w, h = size
    _check_crop(region, w, h, 0)
    exe = shutil.which("ffmpeg")
    if not exe:
        raise RuntimeError("Local region review requires FFmpeg. Use last:true without crop for the original.")
    result = subprocess.run(
        [exe, "-nostdin", "-v", "error", "-i", "pipe:0", "-vf", _crop(region).rstrip(","),
         "-frames:v", "1", "-c:v", "png", "-f", "image2pipe", "pipe:1"],
        input=handle.read_bytes(), capture_output=True, timeout=10,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if result.returncode or not result.stdout.startswith(b"\x89PNG"):
        raise RuntimeError("Could not decode the requested region. Use last:true without crop for the original.")
    return "data:image/png;base64," + base64.b64encode(result.stdout).decode("ascii")


def _render(obs, opts, folder):
    region = opts.get("crop")
    detail = region is not None
    pictures = list(obs.images(dense=opts.get("dense", False), full=opts.get("full", False) or detail,
                               adaptive=True, last=opts.get("last", detail),
                               start=opts.get("from", 0), end=opts.get("to")))
    info = obs.summary
    timeline = [round(t, 3) for t, _ in pictures]
    status = {"s": timeline}
    if "fps" in info:
        status.update(fps=round(info["fps"], 3), frames=info["frames"], missed=info["missed"],
                      failed=info["failed"], end=round(info["seconds"], 3))
    if "feedback" in info:
        status["feedback"] = info["feedback"]
        if "feedback_seconds" in info:
            status["cue_s"] = round(info["feedback_seconds"], 3)
    if info.get("silent_mix"):
        status["silent_mix"] = True
    if info.get("no_terminal_frame"):
        status["no_terminal_frame"] = True
    if not detail and "fps" not in info and pictures and pictures[0][1].byte_count and pictures[0][1].byte_count > 700000:
        # A full-size PNG can exceed the host command pipe even before base64.
        # Use the already archived still and the host's lossless image transport.
        path, _ = resolve_project_relative(pictures[0][1]._client, folder + "/0.png")
        return dict(status=status, folder=folder, still=str(path), images=[])
    if not pictures:
        status["no_pictures_in_range"] = True
    if detail:
        status["crop"] = region
        images = [_detail_url(image, region, obs.capture) for _, image in pictures]
    else:
        images = [_url(image, image.media_type or "image/png") for _, image in pictures]
    sound = None
    if obs.audio and opts.get("sound", not (detail or opts.get("last"))):
        sound = _listening_url(obs.audio, _PAGE_SIZE - 4096 - sum(map(len, images)), opts, status)
        if "from" in opts or "to" in opts:
            status["audio"] = "whole turn, starts at 0"
    return dict(status=status, folder=folder, images=images, sound=sound)


def turn(opts):
    method = opts["method"]
    if method not in ("start", "play", "review", "resume", "close"):
        raise ValueError("Use start, a sequence of actions, review, resume, or close")
    name = opts.get("name", "pie-current")
    meter = _Measurements()
    for namespace in ("uai.network_transport.http", "uai.operation"):
        logger = logging.getLogger(namespace)
        logger.addHandler(meter)
        logger.setLevel(logging.DEBUG)
    started = time.monotonic()
    try:
        with connect_project() as client:
            if method == "review":
                folder = opts["folder"]
                return _render(Observation.open(client, folder), opts, folder)
            if method == "start":
                settings = {k: opts[k] for k in ("archive", "fps", "paced") if k in opts}
                if "archive" in settings:
                    _, path = resolve_project_relative(client, settings["archive"])
                    settings["archive"] = path.as_posix()
                kwargs = {k: opts[k] for k in ("viewport_width", "viewport_height") if k in opts}
                session = client.pie.start(name, snapshot="player", audio=opts.get("audio", False), **kwargs)
                session._player_options(settings)
            else:
                session = client.pie.recover(name)
            if method == "close":
                result = session.close()
                result.raise_for_error()
                return dict(closed=bool(result.payload.get("cleanup_complete")),
                            cleanup_complete=result.payload.get("cleanup_complete"), diagnostics=result.diagnostics)
            options = {**session._player_options(), **opts}
            ready = time.monotonic()
            if method == "resume":
                obs = Observation(session.resume())
            else:
                parts = [_part(session, part) for part in opts.get("inputs", ())]
                # Start configures the session mix. A timed turn may mute just this capture.
                audio = opts.get("audio") if method == "play" and (parts or opts.get("watch")) else None
                obs = session.play(*parts, fps=options.get("fps", 12), paced=options.get("paced", True),
                                   watch_ms=opts.get("watch"), audio=audio)
            finished = time.monotonic()
            meter.values.update(connect_recover=ready-started, play=finished-ready, sdk=finished-started)
            # Keep reviewed evidence separate from native checkpoints. No keys, world
            # state or client credentials in an observation. Never replay on failure.
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
            root = options.get("archive", "tmp/uai-pie")
            folder = obs.save(f"{root}/{stamp}-{uuid.uuid4().hex[:6]}", timings=meter.values)
            return _render(obs, opts, folder)
    finally:
        for namespace in ("uai.network_transport.http", "uai.operation"):
            logging.getLogger(namespace).removeHandler(meter)


# The bridge is live SDK code, not executable text from an asset or a UE response.
_BRIDGE = r'''(async (...inputs) => {
  // Keep control changes in this SDK client. The host only transports player inputs and media.
  const method = typeof inputs[0] === "string" ? inputs.shift() : "play";
  const options = inputs.length && !Array.isArray(inputs[inputs.length-1]) &&
    !inputs[inputs.length-1]?.type ? inputs.pop() : {};
  const key = "uai.player";
  const old = load(key) || {};
  // The SDK owns per-session settings. Only a local replay needs a directory.
  const name = options.name ?? (method === "start" ? null : old.name) ?? "pie-current";
  const args = method === "review" ? {...options, method, folder:options.folder ?? old.folder}
                                   : {...options, method, name};
  if (inputs.length) args.inputs = inputs;
  const send = async data => {
    const source = JSON.stringify(data).replace(/[^\x20-\x7e]/g,c=>"\\u"+c.charCodeAt(0).toString(16).padStart(4,"0"));
    const limit = 1050000;
    let r = await tools.exec_command({cmd:"@'\n"+source+"\n'@ | py -P -X utf8 -m uai.pie_player",yield_time_ms:30000,max_output_tokens:limit});
    let out = r.output;
    while (r.session_id) {
      r = await tools.write_stdin({session_id:r.session_id,chars:"",yield_time_ms:30000,max_output_tokens:limit});
      out += r.output;
    }
    const marker = "UAI_PLAYER_RESULT ";
    const cut = out.indexOf(marker);
    if (cut < 0) throw Error("exit "+r.exit_code+" "+out.substring(0,500));
    if (cut > 0) text(out.slice(0,cut).trim().slice(0,350));
    let reply;
    try { reply = JSON.parse(out.slice(cut+marker.length)); }
    catch { throw Error("exit "+r.exit_code+" incomplete media response"); }
    if (r.exit_code !== 0 || reply.error) throw Error("exit "+r.exit_code+" "+JSON.stringify(reply).slice(0,580));
    return reply;
  };
  try {
    if (method === "start") store(key,{name});
    let reply = await send(args);
    if (reply.folder && (method !== "review" || !options.folder))
      store(key,{...load(key),folder:reply.folder});
    if (method === "close") { text(reply); if (reply.closed) store(key,{}); return; }
    if (reply.parts) {
      // Pages always refer to the captured media. No game input in followups.
      const pages = [reply.data];
      for (let i=1; i<reply.parts; ++i) {
        const next = await send({...options,method:"review",folder:reply.folder,page:i});
        if (next.digest !== reply.digest || next.page !== i) throw Error("Observation changed during delivery");
        pages.push(next.data);
      }
      reply = JSON.parse(pages.join(""));
    }
    text(reply.status);
    if (reply.still) image(await tools.view_image({path:reply.still}));
    for (const frame of reply.images) image(frame);
    if (reply.sound) audio(reply.sound);
  } catch(e) {
    text({error:String(e).slice(0,600),recovery:"Use review for a saved observation, resume for an interrupted flow. Never repeat inputs."});
  }
})'''


def _packet(result, page):
    # The terminal may elide the middle above 1 MiB even for a large token budget.
    # A page is only a transport boundary. Full-resolution samples and PCM are retained.
    width = _PAGE_SIZE
    body = json.dumps(result, separators=(",", ":"), ensure_ascii=True)
    if len(body) <= width:
        return body
    count = (len(body) + width - 1) // width
    if type(page) is not int or not 0 <= page < count:
        raise ValueError("Invalid observation page")
    return json.dumps(dict(page=page, parts=count, folder=result["folder"],
                           digest=hashlib.sha256(body.encode("ascii")).hexdigest(),
                           data=body[page*width:(page+1)*width]), separators=(",", ":"))


if __name__ == "__main__":
    if sys.argv[1:] == ["--bridge"]:
        print(_BRIDGE)
    else:
        try:
            options = json.load(sys.stdin)
            result = turn(options)
            packet = _packet(result, options.get("page", 0))
        except Exception as error:
            result = dict(error=str(error)[:500], code=getattr(error, "code", type(error).__name__),
                          recovery="If a flow is pending, resume. For saved media use review. Do not replay inputs.")
            packet = json.dumps(result, ensure_ascii=True)
        print("UAI_PLAYER_RESULT " + packet)
        sys.exit(1 if "error" in result else 0)
