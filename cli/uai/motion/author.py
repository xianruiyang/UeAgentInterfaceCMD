"""Build ordinary bone_animation HJSON. The editor owns time curves, IK, follow and baking."""
from __future__ import annotations

from fractions import Fraction
import json
from time import perf_counter
import numpy as np
from scipy.spatial.transform import Rotation

from ..workspace import load_hjson
from .pose import Mount, Pose, _sight_rays, finish, frame, opened, package, project, unit


def _plain(value):
    if isinstance(value, (np.generic, np.ndarray)):
        return value.tolist()
    if isinstance(value, Rotation):
        return value.as_quat().tolist()
    raise TypeError(type(value).__name__)


def _write(path, obj):
    text = json.dumps(obj, ensure_ascii=False, default=_plain, allow_nan=False, indent=2)
    path.write_text(text, encoding="utf-8")


def _actor(rig, name):
    if name and ":" in name:
        return name
    client = rig.client
    worlds = finish(client.world.summary()).payload["worlds"]
    paths = [world["object_path"] for world in worlds if world.get("world_type", "editor").lower() == "editor"]
    if len(paths) != 1:
        raise ValueError(f"Pass the actor object_ref for a unique editor world. Candidates: {paths}")
    options = dict(containers=["actors"], fields=["name", "object_ref", "type"])
    items = finish(client.content_graph.compound(target=paths[0],
                   input=dict(section="items", options=options))).payload["sections"]["items"]
    if name is None:
        candidates = [i for i in items if i.get("type") == "/Script/Engine.SkeletalMeshActor"]
        if len(candidates) != 1:
            raise ValueError("Specify actor by name or object_ref. Native SkeletalMeshActor candidates: "
                             f"{candidates[:10]}. For custom actors pass the actor or its mesh component.")
        ref = candidates[0]["object_ref"]
        rig.reference(ref)  # The native frame query checks identity, not just skeleton compatibility.
        return ref
    found = [i["object_ref"] for i in items if i["name"] == name]
    if len(found) != 1:
        similar = [i for i in items if name.casefold() in i["name"].casefold()]
        raise ValueError(f"Expected one actor named {name!r}. Use object_ref from {(similar or items)[:10]}")
    return found[0]


def _create(client, target, kind, **inputs):
    at = {"folder": target.rsplit("/", 1)[0]}
    options = finish(client.asset.find(at=at, text=kind, want="addable", template=True)).payload["items"]
    if len(options) != 1:
        raise ValueError(f"Expected one native {kind} factory, got {options[:4]}")
    factory = dict(options[0]["create"])
    if inputs:
        factory["inputs"] = inputs
    return opened(client, target, create=factory)


def _apply(client, paths, *, editing=False):
    receipt = finish(client.asset.apply(drafts=[str(p) for p in paths])).payload
    if receipt.get("status") != "applied" and not (editing and receipt.get("status") == "unchanged"):
        raise ValueError(receipt.get("status"), receipt.get("issues", receipt))
    return receipt


def _replace(old, new):
    # Explicit omission normally means keep. Only replace the selected binding's source.
    if isinstance(old, dict) and isinstance(new, dict):
        edits = {k: _replace(old.get(k), v) for k, v in new.items()}
        edits.update({k: {"$delete": True} for k in old.keys() - new.keys()})
        return edits
    return new


def _key(value, convert):
    if isinstance(value, dict) and "value" in value:
        return dict(value, value=convert(value["value"]))
    if isinstance(value, tuple) and len(value) == 2 and np.isscalar(value[0]):
        return dict(at=value[0], value=convert(value[1]))
    return dict(value=convert(value))


def _identity(value):
    return value


def _rigid(value):
    return frame(**value) if isinstance(value, dict) else frame(*value)


class Clip:
    """A dedicated editable sequence/output pair. 'name' is a UE package stem without LS_/AS_."""

    def __init__(self, rig, name, actor=None, *, frames, fps, loop_delta=None, binding="Subject"):
        self.rig, self.client = rig, rig.client
        folder, stem = name.rsplit("/", 1)
        self.sequence, self.animation = folder + "/LS_" + stem, folder + "/AS_" + stem
        self.actor, self.binding = actor, binding
        self._actor_ref = None
        self.frames, self.rate = frames, Fraction(str(fps))
        self.delta = loop_delta
        self.sequence_dir = self.animation_dir = None
        self.timing = {}
        self.receipt = self.playback = self.pose = None
        self._saved = False
        self.intent = dict(skeleton_definition=rig.definition, base={"source": "reference"},
                           range=[0, frames], targets={})
        self.intent["output"] = out = dict(anim_sequence=self.animation, start_frame=0,
            sample_rate=dict(numerator=self.rate.numerator, denominator=self.rate.denominator))
        if loop_delta is not None:
            out.update(loop_continuity=True, loop_delta=loop_delta if isinstance(loop_delta, dict)
                       else dict(translation_cm=loop_delta, rotation_xyzw=[0, 0, 0, 1], scale=[1, 1, 1]))

    def cycle(self, events, shift=0):
        """Shift one period [0, frames). Plain via values travel with the preceding (frame, value) event."""
        items = events.items() if isinstance(events, dict) else events
        groups, current = {}, None
        for event in items:
            if isinstance(event, (tuple, list)) and len(event) == 2 and np.isscalar(event[0]):
                t, value = event
                if not 0 <= t < self.frames:
                    raise ValueError(f"Use one period [0, {self.frames}), omitting the repeated end")
                at = (t + shift) % self.frames
                if at in groups:
                    raise ValueError(f"Two cycle events at frame {at}")
                current = groups[at] = [value]
            elif current is not None:
                current.append(event)
            else:
                raise ValueError("Start the path with a (frame, value) event, followed by optional via values")
        if 0 not in groups:
            raise ValueError(f"Specify the seam event at source frame {(-shift) % self.frames} or use unshifted keys")
        keys = groups.pop(0)
        for at, (value, *via) in sorted(groups.items()):
            keys.append((at, value))
            keys.extend(via)
        return keys + [keys[0]] if len(keys) > 1 else keys

    def move(self, bone, keys, span=None, **options):
        """Component positions unless ref names a bone or gives a native reference object."""
        return self._channel(bone, "position", keys, span, **options)

    def transform(self, control, keys, span=None, *, radius_cm=None, orientation_weight=None, **options):
        """One rigid path on a bone or Mount. Use frame(...), (cm, xyzw) or (time, frame(...)).

        Omitting interior times lets one speed law schedule both projections.
        The optional radius converts radians to cm for timing, not for IK weighting.
        """
        fields = {}
        if radius_cm is not None:
            fields["radius_cm"] = radius_cm
        if orientation_weight is not None:
            fields["orientation_weight"] = orientation_weight
        return self._channel(control, "transform", keys, span, relation=fields, convert=_rigid, **options)

    def direction(self, bone, keys, span=None, *, axis=(1, 0, 0), **options):
        """Aim a bone-local axis along reference-space directions, leaving roll free."""
        relation = dict(mode="direction", direction_axis=unit(axis).tolist())
        return self._channel(bone, "position", keys, span, relation=relation, convert=unit, **options)

    def observe(self, bone, keys, view, span=None, *, axis=None, axis_weight=None, **options):
        """Observe a point, or a directed marker as (frame, near_px, far_px[, hint_xyz]).

        A Mount supplies its origin and +X axis. Otherwise pass a bone and local axis
        for paired observations. Only a bearing is inferred from the second pixel.
        Use None for an untimed passage. Returns the point action as usual.
        """
        if isinstance(bone, Mount):
            marker, bone = bone, bone.bone
            options.setdefault("offset", marker.offset())
            if axis is None:
                axis = marker.axis()
        if axis is not None:
            points, directions = [], []
            for at, near, far, *hint in keys:
                xy, end = np.asarray(near, float), np.asarray(far, float)
                if xy.shape != (2,) or end.shape != (2,) or len(hint) > 1:
                    raise ValueError("Use (frame, near_xy, far_xy[, hint_xyz]) for an observed axis")
                d = view.bearing(xy, end - xy, *hint)
                points.append(xy if at is None else (at, xy))
                directions.append(d if at is None else (at, d))
            aim = {k: v for k, v in options.items() if k != "offset"}
            if aim.get("name"):
                aim["name"] += "_axis"
            if axis_weight is not None:
                aim["weight"] = axis_weight
            self.direction(bone, directions, span, axis=axis, **aim)
            keys = points
        relation = dict(mode="camera_projection", camera_hfov_deg=view.hfov, camera_aspect=view.aspect)
        return self._channel(bone, "position", keys, span, ref=dict(space="component", frame=view.frame),
                             relation=relation, convert=view.sample, **options)

    def orient(self, bone, keys, span=None, **options):
        """Absolute xyzw orientations in component space or in the specified reference."""
        return self._channel(bone, "orientation", keys, span, **options)

    def turn(self, bone, keys, span=None, **options):
        """Rotation vectors (degrees) or scipy Rotations about reference-component axes, applied in parent space."""
        return self._channel(bone, "orientation", keys, span, ref=self.rig.parent[bone],
                             convert=lambda v: self.rig.delta(bone, v), **options)

    def joint(self, bone, keys, span=None, **options):
        """Rotation in the definition's local coordinates, e.g. [twist, swing_y, swing_z] in degrees."""
        return self._channel(bone, "orientation", keys, span, ref=self.rig.parent[bone],
                             convert=lambda v: self.rig.local_rotation(bone, v), **options)

    def _channel(self, bone, channel, keys, span, *, ref=None, offset=None, weight=None,
                 timing=None, handoff=None, hold_until=None, name=None, convert=_identity, relation=None):
        if isinstance(bone, Mount):
            control = bone if offset is None else bone.at(offset)
            bone, offset = control.bone, control.frame()
        target = dict(bone=bone)
        if isinstance(ref, Mount):
            ref = dict(binding=self.binding, bone=ref.bone, frame=ref.frame())
        if ref is not None:
            target["reference"] = ref if isinstance(ref, dict) else dict(binding=self.binding, bone=ref)
        if offset is not None:
            target["frame"] = offset if isinstance(offset, dict) else dict(translation_cm=list(offset))
        entries = self.intent["targets"]
        relation = relation or {}
        base = name or f"{bone}_{relation.get('mode', channel)}"
        ident = base
        index = 1
        while ident in entries:
            row = entries[ident]
            prior = {k: v for k, v in row.items() if k != channel}
            if (channel in row and row[channel].get("weight") == weight and
                    row[channel].get("mode", "exact") == relation.get("mode", "exact") and
                    {k: v for k, v in row[channel].items() if k not in ("active", "weight")} == relation and
                    json.dumps(prior, default=_plain, sort_keys=True) == json.dumps(target, default=_plain, sort_keys=True)):
                break
            if name:
                raise ValueError(f"Use another name for {ident} with a different reference, anchor, direction or weight")
            # A target owns the reference and anchor, a channel owns the weight.
            # Keep each implicit combination distinct and reuse it on subsequent spans.
            index += 1
            ident = f"{base}_{index}"
        spec = entries.setdefault(ident, target).setdefault(channel, {})
        spec.update(relation)
        if weight is not None:
            spec["weight"] = weight
        active = spec.setdefault("active", {})
        begin, end = span if span is not None else self.intent["range"]
        action = dict(range=[begin, end], keys=[_key(k, convert) for k in keys])
        if timing is not None:
            action["timing"] = timing
        if handoff is not None:
            action["handoff"] = handoff
        group = next(reversed(active.values()), None)
        if group is None or group["range"][1] != begin:
            group = active[f"span{len(active)+1}"] = dict(range=[begin, end], actions={})
        group["range"][1] = hold_until if hold_until is not None else end
        group["actions"][f"action{len(group['actions'])+1}"] = action
        return action

    def pin(self, bone, point, span, *, offset=None, axes="xyz", ref=None, name=None):
        """Explicit position lock at a bone-local point. Use only for a fixed contact interval."""
        groups = self.intent.setdefault("contacts", {})
        source = dict(bone=bone)
        if offset is not None:
            source["frame"] = dict(translation_cm=list(offset))
        target = dict(space="component") if ref is None else (
            dict(ref) if isinstance(ref, dict) else dict(binding=self.binding, bone=ref))
        target["frame"] = dict(target.get("frame", {}), translation_cm=list(point))
        key = name or f"{bone}_pin{len(groups)+1}"
        if key in groups:
            raise ValueError(f"Choose a distinct name for the contact {key!r}")
        groups[key] = {"range": list(span), "from": source, "target": target, "lock": {"position": list(axes)}}
        return groups[key]

    @property
    def actor_ref(self):
        if self._actor_ref is None:
            self._actor_ref = _actor(self.rig, self.actor)
        return self._actor_ref

    def scene(self):
        """Resolve the current actor or component and check the actual mesh, without creating an asset."""
        rule = self.rig.reference(self.actor_ref)
        return dict(actor=self.actor_ref, mesh=self.rig.mesh, component=rule["component"],
                    component_to_world=rule["component_to_world"])

    def _period(self, *, world, frame=None):
        """Triples use the component frame. Full UE transforms use Sequence world space."""
        delta = self.intent["output"]["loop_delta"]
        if world == isinstance(self.delta, dict) or (world and not np.any(delta["translation_cm"])):
            return delta
        frame = self.scene()["component_to_world"] if frame is None else frame
        q = Rotation.from_quat(frame["rotation_xyzw"])
        scale = np.asarray(frame["scale"], float)
        dp = np.asarray(delta["translation_cm"], float)
        if world:
            return dict(delta, translation_cm=q.apply(dp * scale).tolist())
        # Convert the world action back into a change of the component frame.
        # The component origin also moves if the world action turns about the origin.
        position = np.asarray(frame["translation_cm"], float)
        turn = Rotation.from_quat(delta["rotation_xyzw"])
        travel = dp + turn.apply(position * delta["scale"]) - position
        return dict(delta, translation_cm=(q.inv().apply(travel) / scale).tolist(),
                    rotation_xyzw=(q.inv() * turn * q).as_quat().tolist())

    def _bind(self):
        actor = self.actor_ref
        path = _create(self.client, self.sequence, "LevelSequence")
        f = path / "movie_scene.hjson"
        doc = load_hjson(f)
        scene = doc["movie_scene"]
        scene["display_rate"].update(numerator=str(self.rate.numerator), denominator=str(self.rate.denominator))
        ticks = scene["tick_resolution"]
        count = Fraction(int(ticks["numerator"]), int(ticks["denominator"])) * self.frames / self.rate
        scene["playback_range"]["upper"]["point"]["tick"] = str(round(count))
        scene["bindings"][self.binding] = dict(binding_kind="possessable", object_ref=actor, tracks={})
        _write(f, doc)
        _apply(self.client, [path])
        self.sequence_dir = opened(self.client, self.sequence)

    def save(self, *, edit=False):
        """First save creates the pair. edit=True replaces the named source on the existing pair."""
        t0 = perf_counter()
        if edit or self._saved:
            self.sequence_dir = opened(self.client, self.sequence)
            self._saved = True
        elif self.sequence_dir is None:
            self._bind()
        file = self.sequence_dir / "animation.hjson"
        old = load_hjson(file) if file.exists() else {}
        row = old.get("bone_animation", {}).get(self.binding)
        if self._saved and (not row or package(row.get("output", {}).get("anim_sequence", "")) != self.animation):
            raise ValueError(f"Expected {self.binding} on {self.sequence} to write {self.animation}. Check the reopened binding.")
        paths = [file]
        if not self._saved:
            if self.animation_dir is None:
                self.animation_dir = _create(self.client, self.animation, "AnimSequence", skeleton=self.rig.skeleton)
            paths.append(self.animation_dir)
        source = self.intent
        if self.delta is not None:
            source = dict(source, output=dict(source["output"], loop_delta=self._period(world=True)))
        old.setdefault("bone_animation", {})[self.binding] = _replace(row, source)
        _write(file, old)
        t1 = perf_counter()
        self.receipt = _apply(self.client, paths, editing=self._saved)
        self._saved = True
        t2 = perf_counter()
        self.sequence_dir = opened(self.client, self.sequence)
        self.animation_dir = opened(self.client, self.animation)
        t3 = perf_counter()
        self.pose = Pose(self.rig, self.animation_dir)
        self.source = load_hjson(self.sequence_dir / file.name)["bone_animation"][self.binding]
        self.motion = next((m for r in self.receipt.get("readback", []) for m in r["result"].get("motion", [])
                            if m.get("binding") == self.binding), {})
        self.timing = dict(setup_s=round(t1-t0, 3), apply_s=round(t2-t1, 3), reopen_s=round(t3-t2, 3),
                           apply_reopen_s=round(t3-t1, 3), solve_ms=self.motion.get("solve_ms"))
        return self.pose

    def analysis(self, **options):
        """Measure the native compressed sequence separately from the model keys."""
        args = dict(skeletal_mesh=self.rig.mesh, **options)
        if self.delta is not None and "range_s" not in options and "loop_delta" not in options:
            args["loop_delta"] = self._period(world=False)
        rule = finish(self.client.asset.find(at=self.animation, want="rules", text="motion_analysis", source="ue",
                                              where={"motion": args})).payload["rule"]
        return rule["motion_analysis"]

    def support(self, bone, start, end, offset=(0, 0, 0), normal=(0, 0, 1), *, surface_plane=None):
        """Compressed support over display frames. An optional point on the plane also measures LOD0 skin."""
        t = [float(i / self.rate) for i in (start, end)]
        support = dict(bone=bone, offset_cm=list(map(float, offset)), normal=list(map(float, normal)), reference_s=t[0])
        if surface_plane is not None:
            support["surface_plane_cm"] = list(map(float, surface_plane))
        result = self.analysis(range_s=t, bones=[bone], support=support)
        return result.get("support", result)

    def _pin_windows(self, report):
        """Read back the saved pin, never substitute a component plane for a moving frame."""
        for name, pin in self.source.get("contacts", {}).items():
            site = pin.get("from", {})
            span = pin.get("range", ())
            if (pin.get("target", {}).get("space") != "component" or not site.get("bone") or
                    set(pin.get("lock", {}).get("position", ())) != set("xyz") or
                    len(span) != 2 or not all(isinstance(v, int) for v in span) or
                    not 0 <= span[0] < span[1] <= self.frames):
                report.setdefault("manual_pins", []).append(name)
                continue
            i, k = span
            mark = (site["bone"], i, k if k == self.frames else k-1, site.get("frame", {}).get("translation_cm", [0]*3))
            yield mark, pin["target"].get("frame", {}).get("translation_cm", [0]*3)

    def report(self, bones=(), *, relative=None, supports=()):
        """Compact saved take. Support samples use inclusive display frames, including intermediate half frames."""
        d = self.summary()
        if bones:
            d["extent_cm"] = self.pose.extent(bones, relative)
        markers = supports if isinstance(supports, dict) else {}
        auto = isinstance(supports, dict) or (isinstance(supports, str) and supports == "pins")
        if auto:
            supports = self._pin_windows(d)
        if supports:
            d["support_cm"] = []
            for item in supports:
                mark, plane = item if auto else (item, None)
                b, i, j, *args = mark
                sample = self.support(b, i, j, *args, surface_plane=plane)
                row = dict(bone=b, span=[i, j], **{
                    k: round(float(sample[k]), 4) for k in ("peak_slide_cm", "min_gap_cm", "max_gap_cm", "peak_distance_cm")})
                if plane is not None:
                    row["pin_cm"] = list(plane)
                if "surface" in sample:
                    row["surface"] = sample["surface"]
                elif plane is not None:
                    row["surface_unmeasured"] = sample.get("surface_unmeasured", "unsupported playback query")
                if b in markers:
                    if self.pose.frames != self.frames or not np.isclose(self.pose.fps, float(self.rate)):
                        row["skin_unmeasured"] = "different sample clock"
                    elif np.allclose(args[0], markers[b]["offset_cm"], rtol=0, atol=1e-5):
                        xyz = self.pose.skin_point(markers[b])[i:j+1]
                        slide = np.linalg.norm(xyz[:, :2] - xyz[0, :2], axis=1)
                        row["skin_xy_z"] = [round(float(x), 4) for x in (slide.max(), xyz[:, 2].min(), xyz[:, 2].max())]
                    else:
                        row["skin_unmeasured"] = "different marker"
                d["support_cm"].append(row)
        for unit, ranks in self.playback.get("half", {}).items():
            if not isinstance(ranks, dict):
                continue
            d[unit] = {k: [v[0]["bone"], v[0]["frame"], round(v[0]["score"], 2)]
                       for k, v in ranks.items() if v and k in ("short_reversal", "consecutive_changes")}
        return d

    def summary(self):
        if self.pose is None:
            raise ValueError("Save first or open the native sequence with Rig.read")
        names = ("transform", "orientation", "position", "scale")
        actions = [a for t in self.source.get("targets", {}).values() for k in names
                   for group in t.get(k, {}).get("active", {}).values() for a in group["actions"].values()]
        self.playback = self.analysis()
        data = dict(self.timing, status=self.receipt["status"], solver=self.motion.get("motion_solver"),
                    base=self.motion.get("motion_analysis", {}).get("base", self.source.get("base", {}).get("source", "reference")),
                    actions=len(actions), keys=sum(len(a["keys"]) for a in actions),
                    timed_via=sum("at" in k for a in actions for k in a["keys"][1:-1]),
                    model=[self.pose.fps, self.pose.frames + 1],
                    playback=[self.playback.get("native_hz"), self.playback.get("keys")])
        if self.delta is not None:
            data.update(model_loop=self.pose.loop(), playback_loop=self.motion.get("loop"))
        return data

    def key_errors(self):
        """Peaks at timed integer events, including any proven screen reach gap at a saved ancestor."""
        p = self.pose
        if p is None:
            raise ValueError("Save first to measure the reopened model")
        peaks, screens, aims = {}, [], {}
        world = None

        def local(b, f):
            return Mount(b, f.get("translation_cm", (0, 0, 0)), f.get("rotation_xyzw", (0, 0, 0, 1)))

        def record(kind, error, indices):
            j = int(np.nanargmax(error))
            peaks.setdefault(kind, {})[name] = (round(float(error[j]), 2), int(indices[j]))

        for name, target in self.source.get("targets", {}).items():
            bone = target.get("bone")
            ref = target.get("reference", {})
            frame = target.get("frame", {})
            other = ref.get("bone")
            if (bone not in p.q or (other is not None and other not in p.q) or
                    ref.get("binding", self.binding) != self.binding or
                    set(ref) - {"space", "bone", "binding", "frame"}):
                continue  # An external moving reference requires its own playback.
            control = local(bone, frame)
            base = local(other, ref.get("frame", {}))
            for channel in ("transform", "position", "orientation"):
                spec = target.get(channel, {})
                mode = spec.get("mode", "exact")
                camera = mode == "camera_projection"
                if (not spec or mode not in ("exact", "direction", "camera_projection") or spec.get("axes") or
                        (camera and (ref.get("space") != "component" or "frame" not in ref)) or
                        spec.get("missing") or spec.get("occluded") or
                        not spec.get("confidence", 1)):
                    continue
                events = []
                for group in spec.get("active", {}).values():
                    for action in group["actions"].values():
                        keys = action["keys"]
                        start, end = action.get("range", group.get("range", self.source["range"]))
                        for i, key in enumerate(keys):
                            at = key.get("at", start if i == 0 else end if i == len(keys) - 1 else None)
                            if isinstance(at, (int, float)) and 0 <= at <= p.frames and int(at) == at:
                                events.append((int(at), key["value"]))
                if not events:
                    continue
                indices, values = map(np.asarray, zip(*events))
                if camera:
                    xyz = p.point(control)[indices]
                    lens = (ref["frame"], spec.get("camera_hfov_deg", 90.), spec.get("camera_aspect", 1.))
                    uv = project(xyz, *lens)
                    if spec.get("weight", 1) > 0:
                        screens.append((name, bone, frame.get("translation_cm", (0, 0, 0)),
                                        ref["frame"].get("translation_cm", (0, 0, 0)), indices,
                                        _sight_rays(values[:, :2], *lens)))
                    error = 100 * np.linalg.norm(uv - values[:, :2], axis=1)
                    if not np.all(np.isfinite(error)):
                        peaks.setdefault("behind_camera", {})[name] = (int(np.sum(~np.isfinite(error))),
                                                                    int(indices[np.argmax(~np.isfinite(error))]))
                        if not np.isfinite(error).any():
                            continue
                    kind = "screen_uv_pct"
                    record(kind, error, indices)
                    continue
                xyz, turn = p.transform(control, relative=base if other else None)
                xyz, turn = xyz[indices], turn[indices]
                if not other:
                    if ref.get("space") == "sequence_world":
                        if world is None:
                            world = self.scene()["component_to_world"]
                        rotation = Rotation.from_quat(world["rotation_xyzw"])
                        xyz = rotation.apply(xyz * world["scale"]) + world["translation_cm"]
                        turn = rotation * turn
                    if "frame" in ref:
                        xyz = base.rotation.inv().apply(xyz - base.origin)
                        turn = base.rotation.inv() * turn
                if mode == "direction":
                    axis = spec.get("direction_axis", (1, 0, 0))
                    if not ref and spec.get("weight", 1) > 0:
                        for t, d in events:
                            aims[bone, t] = (control.axis(axis), d) if (bone, t) not in aims else (None, None)
                    dots = np.sum(turn.apply(unit(axis)) * values, axis=1) / np.linalg.norm(values, axis=1)
                    record("axis_deg", np.degrees(np.arccos(np.clip(dots, -1., 1.))), indices)
                else:
                    if channel != "orientation":
                        pts = [v["translation_cm"] for v in values] if channel == "transform" else values
                        record("point_cm", np.linalg.norm(xyz - pts, axis=1), indices)
                    if channel != "position":
                        q = [v["rotation_xyzw"] for v in values] if channel == "transform" else values
                        record("rotation_deg", np.degrees((Rotation.from_quat(q).inv() * turn).magnitude()), indices)
        for name, bone, offset, eye, indices, rays in screens:
            for t, ray in zip(indices, rays):
                axis, direction = aims.get((bone, t), (None, None))
                gap = None
                for base, span, required in p._reach_path(bone, t, eye, offset, axis, direction, ray):
                    if required <= span:
                        break  # Each parent adds at least as much span as distance to the ray.
                    if base != bone:
                        gap = base, round(float(required - span), 2)
                if gap and gap[1] > 0:
                    row = peaks.setdefault("screen_chain_gap_cm", {})
                    key = f"{name} from {gap[0]}"
                    if key not in row or row[key][0] < gap[1]:
                        row[key] = (gap[1], int(t))
        return peaks

    def brief(self, bones=(), *, relative=None, supports=()):
        """Short readback for iteration. Dict selectors limit each bone to requested axes, e.g. {b: 'yz'}."""
        row = self.report(bones, relative=relative, supports=supports)
        lines = [f"{row['status']} {row['solver']}/{row['base']} actions/keys/timed-via "
                 f"{row['actions']}/{row['keys']}/{row['timed_via']} setup {row['setup_s']}s "
                 f"solve {row['solve_ms']}ms apply+reopen {row['apply_reopen_s']}s "
                 f"model/play Hz,keys {row['model']}/{row['playback']}"]
        for kind, peaks in self.key_errors().items():
            name, (error, at) = max(peaks.items(), key=lambda pair: pair[1][0])
            lines.append(f"model key peak {kind} {name} {error}@{at}")
        if loop := row.get("model_loop"):
            x, y = loop["first_last_cm"]
            lines.append(f"root cm {loop['delta_cm']} step {x}/{y} range {loop['step_range_cm']} "
                         f"end cm,deg {loop['worst_relative_cm'][1]},{loop['worst_local_deg'][1]}")
            m = row.get("playback_loop") or {}
            keys = ("root_translation_cm", "root_rotation_deg", "root_scale_difference",
                    "linear_seam_cm_s", "angular_seam_deg_s")
            lines.append("play seam cm,deg,scale,cm/s,deg/s " + " ".join(str(m.get(k, "?")) for k in keys))
        if bones:
            lines.append(f"cm min@frame max@frame relative to {relative or 'component'}")
        for b, limits in row.get("extent_cm", {}).items():
            axes = bones[b] if isinstance(bones, dict) else "xyz"
            spans = []
            for axis in axes:
                lo, hi, i, j = limits["xyz".index(axis)]
                spans.append(f"{axis} {lo}@{i} {hi}@{j}")
            lines.append(f"{b} " + " ".join(spans))
        for sample in row.get("support_cm", []):
            pin = f" pin {np.round(sample['pin_cm'], 3).tolist()}" if "pin_cm" in sample else ""
            lines.append(f"{sample['bone']} {sample['span']}{pin} slide/gap cm {sample['peak_slide_cm']} "
                         f"{sample['min_gap_cm']}..{sample['max_gap_cm']}")
            if "skin_xy_z" in sample:
                lines[-1] += f" skin XY slide/Z min/max {sample['skin_xy_z']}"
            if "skin_unmeasured" in sample:
                lines[-1] += f" skin unmeasured ({sample['skin_unmeasured']})"
            if "surface" in sample:
                s = sample["surface"]
                lines[-1] += (f" LOD0 low vs pin Z {s['min_gap_cm']:.3f}@{float(self.rate)*s['min_gap_s']:.2f}"
                              f"..{s['max_gap_cm']:.3f}@{float(self.rate)*s['max_gap_s']:.2f}")
            if "surface_unmeasured" in sample:
                lines[-1] += f" LOD0 unmeasured ({sample['surface_unmeasured']})"
        if row.get("manual_pins"):
            lines.append("measure separately: " + ", ".join(row["manual_pins"]))
        for unit in self.playback.get("half", {}):
            for kind, (bone, frame, score) in row.get(unit, {}).items():
                lines.append(f"{unit} {kind} {bone}@{frame} {score}")
        return "\n".join(lines)
