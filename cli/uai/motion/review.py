"""Independent inspection of saved motion. No draft application or viewport updates."""
from __future__ import annotations

import math
import numpy as np
from scipy.spatial.transform import Rotation

from .. import video
from .pose import View, _payload, finish, object_path


def intersections(clip, *, lod=0, step=.5, limit=128, window=None, brief=False):
    """Saved surface review. An optional inclusive frame window is for local iteration only.

    Return (summary, native result). Use brief=True for a short text summary.
    """
    first, last = (0, clip.frames) if window is None else window
    result = _payload(clip.client.animation.sequence_surface_intersections(
        clip.animation, clip.rig.mesh, lod, start_frame=first, end_frame=last,
        step_frames=step, event_limit=limit))
    scope = result["coverage"]
    local = result["local_crossing_review"]

    def bone(side):
        rows = side["line_bones"]["top_bones"]
        return rows[0]["bone"] if rows else None

    events = [[e["priority"], e["start_frame"], e["end_frame"], e["peak_frame"],
               bone(e["side_a"]), bone(e["side_b"]), round(e["line_length_cm"], 2)]
              for e in local["events"] if e["priority"] not in ("extent_unresolved", "light_observation")]
    pairs = {}
    for e in local["events"]:
        pair = tuple(sorted((bone(e["side_a"]) or "?", bone(e["side_b"]) or "?")))
        item = pairs.setdefault(pair, [0, e["peak_frame"], -1.])
        item[0] += 1
        if e["line_length_cm"] > item[2]:
            item[1:] = [e["peak_frame"], e["line_length_cm"]]
    # Include unresolved and low-priority pairs as well. A line is a
    # locator, not a measure of penetration depth or visual severity.
    groups = [[*pair, count, peak, round(length, 2)] for pair, (count, peak, length) in pairs.items()]
    summary = dict(samples=scope["sample_count"], span=[scope["start_frame"], scope["end_frame"]],
                   step=scope["step_frames"], seconds=scope["timing_seconds"]["total"],
                   crossings=result["crossings"]["event_count"],
                   coplanar=result["coplanar_overlaps"]["event_count"], counts=local["event_counts"],
                   omitted={k: v for k, v in local["omitted_counts"].items() if v},
                   review=events[:10], more=max(0, len(events)-10),
                   pairs=groups[:16], more_pairs=max(0, len(groups)-16))
    if not brief:
        return summary, result
    full = (lod == 0 and summary["span"] == [0, clip.frames] and step == .5
            and scope["sample_count"] == 2 * clip.frames + 1)
    counts = local["event_counts"]
    labels = ("priority_review", "regular_review", "above_light_extent_unresolved",
              "extent_unresolved", "light_observation")
    lines = [
        f"{'full' if full else 'partial'} LOD{lod} {summary['span']} step {summary['step']} "
        f"{summary['samples']} samples {summary['seconds']:.2f}s crossings/coplanar "
        f"{summary['crossings']}/{summary['coplanar']}",
        "priority/regular/above-light unresolved/unresolved/light " + "/".join(str(counts[k]) for k in labels),
    ]
    if summary["omitted"]:
        lines.append(f"native events omitted {summary['omitted']}")
    if groups:
        lines.append("pairs count@peak_frame:longest_line_cm " + " ".join(
            f"{a}/{b} {n}@{t}:{length}" for a, b, n, t, length in groups[:10]))
        if len(groups) > 10:
            lines.append(f"{len(groups)-10} more pairs in local_crossing_review.events")
    return "\n".join(lines), result


def capture(clip, direction, *, center=None, height_cm=None, size=(720, 720), distance=None,
            velocity=None, frames=None, timeout=300, component_space=False, scene=None, attachments=(),
            debug=False, sequence_post_process=False):
    """Capture saved playback. Set debug=True or pass bone names for active control markers.

    World/component anchors are yellow and relative anchors blue. Markers follow
    the actual playing mesh, including the bone-local control offset. The camera
    uses world space unless component_space=True. Set sequence_post_process
    to use the shot's post effects when available. Attachments are preview only.
    """
    width, height = size
    rig = clip.rig
    span = float(height_cm if height_cm is not None else max(rig.size)*1.3)
    distance_from_span = distance is None
    distance = float(distance if distance is not None else span*3)
    axis = np.asarray(direction, float)
    target = np.asarray(rig.center if center is None else center, float)
    if component_space or center is None or (velocity is None and clip.delta is not None):
        frame = (scene if scene is not None else clip.scene())["component_to_world"]
        rotation = Rotation.from_quat(frame["rotation_xyzw"])
        scale = np.asarray(frame["scale"])
        if component_space or center is None:
            target = rotation.apply(target * scale) + frame["translation_cm"]
        if component_space:
            axis = rotation.apply(axis)
            if velocity is not None:
                velocity = rotation.apply(np.asarray(velocity) * scale)
        if height_cm is None:
            factor = np.max(np.abs(scale))
            span *= factor
            if distance_from_span:
                distance *= factor
    if not np.linalg.norm(axis) or distance <= 0:
        raise ValueError("Use a nonzero camera direction and positive distance")
    eye = target + axis * (distance / np.linalg.norm(axis))
    if velocity is None:
        velocity = np.zeros(3)
        if clip.delta is not None:
            delta = clip._period(world=False, frame=frame)
            velocity = rotation.apply(np.asarray(delta["translation_cm"]) * scale) * (float(clip.rate) / clip.frames)
    fov = math.degrees(2 * math.atan(span * width / (2 * distance * height)))
    view = dict(eye_cm=eye.tolist(), target_cm=target.tolist(), fov_degrees=fov,
                velocity_cm_s=list(map(float, velocity)))
    if sequence_post_process:
        view["sequence_post_process"] = True
    times = list(range(clip.frames + (clip.delta is None))) if frames is None else list(frames)
    params = dict(view=view, frames=times, width=width, height=height,
                  write_individual_frames=True, create_frame_sheet=False,
                  saved_animation=dict(binding=clip.binding, asset_path=object_path(clip.animation)))
    if attachments:
        params["saved_animation"]["attachments"] = list(attachments)
    if debug is not False:
        if debug is not True:
            debug = [debug] if isinstance(debug, str) else list(debug)
            if not debug or not all(isinstance(bone, str) and bone.strip() for bone in debug):
                raise ValueError("Use debug=True or a nonempty list of bone names")
        params["debug_active_controls"] = debug
    receipt = finish(clip.client.capture.image_execute(subject_ref="capture-subject:asset:"+object_path(clip.sequence),
                     policy_id="policy:image-capture:level-sequence/v1", parameters=params), timeout)
    data = video._receipt(receipt)
    if data.get("saved_animation") != params["saved_animation"] or data.get("camera_source") != "capture_view":
        raise RuntimeError("The capture did not confirm saved playback and the requested camera. Check the editor plugin.")
    if debug is not False and (data.get("debug_active_controls") != debug or
                               any("active_control_counts" not in f for f in data["frames"])):
        raise RuntimeError("The editor did not confirm active control markers for the requested frames.")
    if len(times) != len(data["frames"]) or any(abs(f["actual_display_frame"] - t) > 1.e-3
                                               for t, f in zip(times, data["frames"])):
        raise RuntimeError("The player did not visit all requested display frames")
    return receipt


def movies(clip, prefix, directions, *, speeds=(1.,), repeat=1, **camera):
    """Render each view once, optionally with capture's debug markers. Encode all views side by side."""
    # Validate every destination before allocating any UE captures.
    outputs = []
    for speed in speeds:
        video._seconds(speed)
        relative = f"{prefix}-{speed:g}x.mp4"
        path, _ = video.resolve_project_relative(clip.client, relative)
        video._output(path)
        outputs.append((relative, speed))
    if not outputs:
        return []
    if isinstance(directions, View):
        view = directions
        directions = [view.direction]
        camera = dict(dict(center=view.center, component_space=True, size=view.size, distance=view.distance,
                           height_cm=view.height_cm, velocity=(0, 0, 0)), **camera)
    if "scene" not in camera and (camera.get("component_space") or camera.get("center") is None or
                                  (camera.get("velocity") is None and clip.delta is not None)):
        camera["scene"] = clip.scene()
    if "attachments" in camera:
        camera["attachments"] = tuple(camera["attachments"])
    if camera.get("frames") is not None:
        camera["frames"] = tuple(camera["frames"])
    if "debug" in camera and not isinstance(camera["debug"], (bool, str)):
        camera["debug"] = tuple(camera["debug"])
    views = [capture(clip, direction, **camera) for direction in directions]
    return [video.encode_views(views, destination, speed=speed, repeat=repeat)
            for destination, speed in outputs]
