"""Read-only reference geometry and native-key measurements for skeletal motion."""
from __future__ import annotations

from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation

from .._brief import _reported_payload
from ..workspace import load_hjson


def sweep_residual(point, guide, driver, *, parent=None, min_share=0., lateral=1.):
    """Soft displacement errors for a driving chain, one xyz row per interval.

    point and guide are candidate and intended marker positions in a common
    frame. driver and optional parent are (origins, scipy Rotations) in that
    frame. Use a moving parent to exclude its carry. Rigid transforms only.
    """
    point, guide = np.asarray(point, float), np.asarray(guide, float)
    if point.ndim != 2 or point.shape[1] != 3 or guide.shape != point.shape:
        raise ValueError("point and guide must be matching (samples, 3) arrays")

    def carry(frame):
        origins, rotations = frame
        if np.shape(origins) != point.shape or rotations.single or len(rotations) != len(point):
            raise ValueError("Each frame needs one origin and rotation per sample")
        # Transport both endpoints, so neither pose is privileged. Subtract
        # adjacent carries to isolate the motion introduced between frames.
        radius = point - origins
        delta = rotations[1:] * rotations[:-1].inv()
        forward = delta.apply(radius[:-1]) - radius[:-1]
        backward = delta.inv().apply(radius[1:]) - radius[1:]
        return np.diff(origins, axis=0) + .5 * (forward - backward)

    if len(point) < 2:
        return np.empty((0, 3))
    motion = carry(driver)
    if parent is not None:
        motion -= carry(parent)
    step = np.diff(guide, axis=0)
    length = np.linalg.norm(step, axis=1, keepdims=True)
    direction = np.divide(step, length, out=np.zeros_like(step), where=length > 0)
    along = (direction * motion).sum(axis=1, keepdims=True)
    deficit = np.minimum(along - min_share * length, 0.)
    error = direction * deficit + lateral * (motion - along * direction)
    return np.where(length > 0, error, 0.)


def package(path):
    return str(path).rsplit(".", 1)[0]


def object_path(path):
    name = package(path)
    return name + "." + name.rsplit("/", 1)[-1]


def finish(result, timeout=300):
    result.raise_for_error()
    if result.operation:
        result = result.operation.finish(poll_seconds=.08, timeout=timeout)
        result.raise_for_error()
    return result


def _payload(result):
    return _reported_payload(finish(result))


def opened(client, path, **kwargs):
    return Path(_payload(client.asset.open(at=package(path), **kwargs))["draft"])


def unit(v):
    """Normalize a finite 3-vector before serializing a direction or constructing a frame."""
    v = np.asarray(v, float)
    n = np.linalg.norm(v)
    if v.shape != (3,) or not np.isfinite(n) or n < 1e-9:
        raise ValueError("Use a finite nonzero 3-vector. A rigid frame needs two nonparallel directions")
    return v / n


def _axes(axis, side):
    """Local X and the positive Y half-plane, expressed in one common frame."""
    x = unit(axis)
    z = unit(np.cross(x, unit(side)))
    return Rotation.from_matrix(np.column_stack((x, np.cross(z, x), z)))


def _rotation(value):
    return value if isinstance(value, Rotation) else Rotation.from_quat(value)


def frame(translation_cm, rotation_xyzw, side=None):
    """Rigid pose from cm and a quaternion/Rotation, or cm, +X direction and +Y guide."""
    position = np.asarray(translation_cm, float)
    turn = _axes(rotation_xyzw, side) if side is not None else _rotation(rotation_xyzw)
    if position.shape != (3,) or not turn.single or not np.isfinite(position).all():
        raise ValueError("Use one finite position and one orientation per transform knot")
    return dict(translation_cm=position.tolist(), rotation_xyzw=turn.as_quat().tolist())


def project(points, frame, hfov, aspect):
    """Perspective UV in a UE optical frame. Points behind the camera have no observation."""
    q = Rotation.from_quat(frame.get("rotation_xyzw", [0, 0, 0, 1]))
    xyz = q.inv().apply(np.asarray(points, float) - frame.get("translation_cm", [0, 0, 0]))
    depth = xyz[..., :1]
    k = .5 / np.tan(np.radians(hfov) * .5)
    return .5 + xyz[..., 1:] * [k, -aspect*k] / np.where(depth > 1e-8, depth, np.nan)


def _sight_rays(uv, frame, hfov, aspect):
    """Inverse of project up to depth, with upper-left normalized image coordinates."""
    xy = (np.asarray(uv, float) - .5) * [1., -1. / aspect]
    f = .5 / np.tan(np.radians(hfov) * .5)
    rays = np.concatenate((np.full_like(xy[..., :1], f), xy), axis=-1)
    return Rotation.from_quat(frame.get("rotation_xyzw", [0, 0, 0, 1])).apply(
        rays / np.linalg.norm(rays, axis=-1, keepdims=True))


class View:
    """A fixed component-space view shared by image observations, model readback and capture."""

    def __init__(self, direction, center, height_cm, size, distance=None):
        self.direction, self.center = unit(direction), np.asarray(center, float)
        self.size = tuple(size)
        self.height_cm = float(height_cm)
        self.distance = 3*self.height_cm if distance is None else float(distance)
        w, h = self.size
        if min(w, h, self.height_cm, self.distance) <= 0:
            raise ValueError("Use positive view dimensions, height and distance")
        self.aspect = w / h
        self.hfov = float(np.degrees(2 * np.arctan(self.height_cm * self.aspect / (2 * self.distance))))
        forward = -self.direction
        right = unit(np.cross([0., 0., 1.], forward))
        q = _axes(forward, right)
        self.frame = dict(translation_cm=(self.center - forward*self.distance).tolist(),
                          rotation_xyzw=q.as_quat().tolist())

    def project(self, points):
        """Component positions to pixels measured from the top left of the active image."""
        return project(points, self.frame, self.hfov, self.aspect) * self.size

    def align(self, points, pixels):
        """Fit one pan and scale for an entire shot at fixed direction and distance."""
        xyz, xy = np.asarray(points, float), np.asarray(pixels, float)
        if (xyz.ndim != 2 or xyz.shape[1] != 3 or xy.shape != (len(xyz), 2) or
                len(xyz) < 2 or not np.isfinite(xyz).all() or not np.isfinite(xy).all()):
            raise ValueError("Pair at least two component-space positions with image pixels")
        q = Rotation.from_quat(self.frame["rotation_xyzw"])
        depth, right, up = q.inv().apply(xyz - self.frame["translation_cm"]).T
        if np.any(depth <= 1.e-8):
            raise ValueError("Choose a view with all calibration points in front of the camera")
        # Solve [f, f*pan_right, f*pan_up] in pixel space. Moving within the
        # image plane leaves all depths unchanged, including off-axis points.
        system = np.zeros((len(xyz), 2, 3))
        system[:, 0, 0], system[:, 1, 0] = right, -up
        system[:, 0, 1], system[:, 1, 2] = -1., 1.
        system /= depth[:, None, None]
        centered = xy - .5 * np.asarray(self.size)
        fit, _, rank, _ = np.linalg.lstsq(system.reshape(-1, 3), centered.ravel(), rcond=None)
        f, x, y = fit
        if rank < 3 or f <= 0:
            raise ValueError("Use separated anchors and check point order and camera direction")
        center = self.center + q.apply([0., x / f, y / f])
        return View(self.direction, center, self.distance * self.size[1] / f, self.size, self.distance)

    def bearing(self, origin, delta_px, hint=None):
        """Component axis from near pixel XY or component XYZ, screen delta and optional 3D hint."""
        q = Rotation.from_quat(self.frame["rotation_xyzw"])
        origin = np.asarray(origin, float)
        if origin.shape == (2,):
            ray = _sight_rays(origin / self.size, self.frame, self.hfov, self.aspect)
        else:
            ray = unit(origin - self.frame["translation_cm"])
            if ray @ self.direction >= 0.:
                raise ValueError("The axis origin must be in front of the camera")
        dx, dy = delta_px
        across = q.apply(unit([0., dx, -dy]))
        if hint is None:
            return across
        # The perspective differential kills the local sight ray. Replacing
        # only the perpendicular part preserves foreshortening about that ray.
        prior = unit(hint)
        depth = ray @ prior
        width = np.linalg.norm(prior - depth * ray)
        if width < 1.e-8:
            raise ValueError("A purely radial hint has no visible bearing")
        return unit(ray * depth + unit(across - (ray @ across) * ray) * width)

    def sample(self, pixels):
        x, y = np.asarray(pixels, float) / self.size
        return [float(x), float(y), 0.]


class Mount:
    """One rigid bone-local frame shared by IK markers, orientation goals and saved playback."""

    def __init__(self, bone, offset=(0, 0, 0), rotation=(0, 0, 0, 1)):
        self.bone = bone
        self.origin = np.asarray(offset, float)
        self.rotation = _rotation(rotation)

    def at(self, point=(0, 0, 0), rotation=None):
        """Another fixed control expressed in this frame, still stored relative to the same bone."""
        q = self.rotation if rotation is None else self.rotation * _rotation(rotation)
        return Mount(self.bone, self.offset(point), q)

    def frame(self):
        """The constant bone-local transform used for attachment, authoring and verification."""
        return frame(self.origin, self.rotation)

    def offset(self, point=(0, 0, 0)):
        """A marker in mount coordinates to a bone-local offset for move, pin or Pose.point."""
        return self.origin + self.rotation.apply(point)

    def aim(self, axis, side):
        """Absolute bone rotation for orient. Directions must be expressed in the goal's reference."""
        return _axes(axis, side) * self.rotation.inv()

    def axis(self, vector=(1, 0, 0)):
        """A direction in mount coordinates to a bone-local unit axis for direction goals/readback."""
        return self.rotation.apply(unit(vector))

    def mesh(self, path, center=(0, 0, 0), *, scale=(1, 1, 1), rotation=None):
        """Build an entry for capture(attachments=...). The optional local rotation is xyzw or Rotation."""
        q = self.rotation
        if rotation is not None:
            q = q * (rotation if isinstance(rotation, Rotation) else Rotation.from_quat(rotation))
        return dict(bone=self.bone, mesh=object_path(path), translation_cm=self.offset(center).tolist(),
                    rotation_xyzw=q.as_quat().tolist(), scale=np.asarray(scale, float).tolist())

    def box(self, center, size):
        """Preview a box with its full dimensions in cm along the mount's axes."""
        return self.mesh("/Engine/BasicShapes/Cube", center, scale=np.asarray(size, float) / 100.)


class Rig:
    """One definition, its actual mesh and the native reference frames. Units are cm and xyzw."""

    def __init__(self, client, definition, mesh=None):
        self.client, self.definition = client, package(definition)
        self.data = load_hjson(opened(client, definition) / "skeleton-definition.hjson")
        self.skeleton = self.data["skeleton"]
        asset = mesh or self.data.get("target_mesh")
        if not asset:
            raise ValueError("Specify the mesh for a definition without a target_mesh")
        self.mesh = object_path(asset)
        box = load_hjson(opened(client, asset) / "mesh.hjson")["mesh"]["bounds"]["BoxSphereBounds"]
        self.center = np.array(box["Origin"]["value"], float)
        self.size = 2 * np.array(box["BoxExtent"]["value"], float)
        self.frames = self.reference()["frames"]
        self.parent = {k: v.get("parent") for k, v in self.frames.items()}
        self.bones = [k for k, v in self.frames.items() if v.get("in_mesh")]
        self.missing = [k for k in self.bones if "reference_component" not in self.frames[k]]
        self.xyz, self.q, self.scale = {}, {}, {}
        for name, frame in self.frames.items():
            if ref := frame.get("reference_component"):
                self.xyz[name] = np.asarray(ref["translation_cm"], float)
                self.q[name] = Rotation.from_quat(ref["rotation_xyzw"])
                self.scale[name] = np.asarray(ref["scale"], float)

    def reference(self, component=None):
        """All native reference frames, optionally with the actor's actual component in world space."""
        return self._frames(**({"component": component} if component else {}))

    def _frames(self, **options):
        address = dict(root=self.definition, file="skeleton-definition.hjson", key=["bones"])
        selection = dict(mesh=self.mesh, **options)
        return _payload(self.client.asset.find(at=address, source="ue", want="rules", text="frames",
                                               select=selection))["rule"]

    def surface(self, bones, toward):
        """Extreme reference LOD0 vertex by dominant bone, along a component direction.

        Returns a map by native bone name. A bone without a dominated vertex is absent.
        offset_cm is a rigid approximation. Pose.skin_point uses all influences.
        """
        names = [bones] if isinstance(bones, str) else list(bones)
        direction = np.asarray(toward, float)
        if direction.shape != (3,) or not np.isfinite(direction).all() or not np.any(direction):
            raise ValueError("toward must be a nonzero finite component vector")
        direction = direction / np.max(np.abs(direction))
        rule = self._frames(surface=dict(bones=names, toward=direction.tolist()))
        if "surface" not in rule:
            raise RuntimeError("This editor does not yet support surface selection in reference queries")
        return rule["surface"]

    def summary(self, bones=()):
        rows = self.data["bones"]
        return dict(size_cm=self.size.round(2).tolist(), center_cm=self.center.round(2).tolist(),
                    total=len(self.frames), in_mesh=len(self.bones), missing=self.missing,
                    undeclared=sorted(self.frames.keys() - rows.keys()),
                    joints={b: [self.parent[b], *self.xyz[b].round(2).tolist(), rows.get(b, {}).get("rotation")]
                            for b in bones})

    def joints(self, bones):
        """Reference coordinates and positive joint axes at the calibrated zero, in reference component space."""
        order = {"hinge": ("angle",), "ball": ("twist", "swing_y", "swing_z"),
                 "rotation_vector": ("rot_x", "rot_y", "rot_z")}
        def scalar(v):
            return v if isinstance(v, (int, float)) else "dynamic"

        selected = {}
        for b in bones:
            row = self.data["bones"][b]
            frame = self.frames[b]
            kind = row.get("rotation")
            item = selected[b] = dict(rotation=kind, reference=frame.get("reference_coordinates"))
            if kind in order and "zero_local" in frame:
                basis = Rotation.from_quat(frame["zero_local"]["rotation_xyzw"]) * Rotation.from_quat(frame["joint_basis_xyzw"])
                if self.parent[b]:
                    basis = self.q[self.parent[b]] * basis
                item["axes"] = dict(zip(order[kind], basis.as_matrix().T.round(4).tolist()))
            limits = row.get("limits", {})
            if limits:
                # Preserve the native expression when explicitly requested via data.
                # Do not flatten conditional bounds to a guessed constant.
                axes = {}
                for axis, spec in limits.get("axes", {}).items():
                    mode = spec.get("kind")
                    if mode == "locked":
                        axes[axis] = scalar(spec.get("value"))
                    elif mode == "limited":
                        axes[axis] = [scalar(spec.get("min")), scalar(spec.get("max"))]
                    else:
                        axes[axis] = mode
                if axes:
                    item["limits"] = axes
                if regions := limits.get("regions"):
                    item["regions"] = {}
                    for name, region in regions.items():
                        info = item["regions"][name] = dict(type=region.get("type"), axes=region.get("axes"))
                        radii = region.get("radii")
                        if isinstance(radii, dict) and all(isinstance(radii.get(k), list) for k in ("negative", "positive")):
                            info.update(center=region.get("center"), negative=list(map(scalar, radii["negative"])),
                                        positive=list(map(scalar, radii["positive"])))
        return selected

    def offset(self, bone, point):
        """Component reference point to a bone-local anchor, including reference scale."""
        return self.q[bone].inv().apply(np.asarray(point) - self.xyz[bone]) / self.scale[bone]

    def mount(self, bone, origin, axis, side):
        """Reference component point, +X direction and +Y guide to a constant frame on a bone."""
        return Mount(bone, self.offset(bone, origin), self.q[bone].inv() * _axes(axis, side))

    def delta(self, bone, rotation):
        """Convert a reference-component axis rotation into an absolute parent-local goal."""
        parent = self.parent[bone]
        if not isinstance(rotation, Rotation):
            rotation = Rotation.from_rotvec(rotation, degrees=True)
        desired = rotation * self.q[bone]
        return (self.q[parent].inv() * desired if parent else desired).as_quat()

    def local_rotation(self, bone, angles):
        """Convert one authored joint goal through the calibrated zero and basis. No IK or constraint projection."""
        frame = self.frames[bone]
        mode = self.data["bones"][bone].get("rotation")
        zero = Rotation.from_quat(frame["zero_local"]["rotation_xyzw"])
        basis = Rotation.from_quat(frame["joint_basis_xyzw"])
        if mode == "ball":
            twist, swing_y, swing_z = angles
            spin = Rotation.from_rotvec([twist, 0, 0], degrees=True)
            local = Rotation.from_rotvec([0, swing_y, swing_z], degrees=True) * spin
        elif mode == "hinge":
            local = Rotation.from_rotvec([float(angles), 0, 0], degrees=True)
        elif mode == "rotation_vector":
            local = Rotation.from_rotvec(angles, degrees=True)
        elif mode == "orientation":
            local = Rotation.from_quat(angles)
        else:
            raise ValueError(f"{bone}: no calibrated rotation channel ({mode!r})")
        return (zero * basis * local * basis.inv()).as_quat()

    def read(self, animation):
        return Pose(self, opened(self.client, animation))


class Pose:
    """FK measurements of reopened native model keys. No solving or changes to any bone track."""

    def __init__(self, rig, directory):
        self.rig, self.directory = rig, Path(directory)
        data = load_hjson(self.directory / "animation.hjson")
        if package(data["skeleton"]) != package(rig.skeleton):
            raise ValueError("The native clip and reference use different skeletons")
        self.frames = int(data["number_of_frames"])
        rate = data["frame_rate"]["fields"]
        self.fps = rate["Numerator"]["literal"] / rate["Denominator"]["literal"]
        self.tracks = data["bone_tracks"]
        self.xyz, self.q, self.local_q, self.scale = {}, {}, {}, {}
        for bone in rig.bones:
            if bone in rig.xyz:
                self._compose(bone)

    def _compose(self, bone):
        if bone in self.xyz:
            return
        anchor = self.rig.frames[bone]["reference_local"]
        fields = self.tracks.get(bone, {}).get("fields", {})

        def channel(name, ref):
            items = fields.get(name, {}).get("items")
            keys = np.array([i["components"] for i in items] if items else [anchor[ref]], float)
            if len(keys) not in (1, self.frames + 1):
                raise ValueError(f"{bone}.{name}: expected 1 or {self.frames + 1} samples, got {len(keys)}")
            return np.broadcast_to(keys, (self.frames + 1, keys.shape[-1]))

        xyz = channel("PosKeys", "translation_cm")
        q = self.local_q[bone] = Rotation.from_quat(channel("RotKeys", "rotation_xyzw"))
        scale = channel("ScaleKeys", "scale")
        parent = self.rig.parent[bone]
        if parent:
            self._compose(parent)
            xyz = self.xyz[parent] + self.q[parent].apply(xyz * self.scale[parent])
            q = self.q[parent] * q
            scale = self.scale[parent] * scale
        self.xyz[bone], self.q[bone], self.scale[bone] = xyz, q, scale

    def point(self, bone, offset=None, relative=None):
        """All native samples in component space or the moving reference's local frame."""
        if isinstance(bone, Mount):
            offset = bone.offset() if offset is None else bone.offset(offset)
            bone = bone.bone
        pos = self.xyz[bone]
        if offset is not None:
            pos = pos + self.q[bone].apply(self.scale[bone] * np.asarray(offset))
        if isinstance(relative, Mount):
            pos = (self.q[relative.bone] * relative.rotation).inv().apply(pos - self.point(relative)) / self.scale[relative.bone]
        elif relative:
            pos = self.q[relative].inv().apply(pos - self.xyz[relative]) / self.scale[relative]
        return pos

    def transform(self, control, relative=None):
        """Return (positions_cm, scipy Rotation) for a bone or fixed control at every saved sample."""
        def axes(x):
            return self.q[x.bone] * x.rotation if isinstance(x, Mount) else self.q[x]
        orientation = axes(control)
        xyz = self.point(control)
        if relative is not None:
            # Match native target residuals. Scale moves the anchors, but the
            # axes of a rigid reference measure actual centimetres.
            inv = axes(relative).inv()
            xyz = inv.apply(xyz - self.point(relative))
            orientation = inv * orientation
        return xyz, orientation

    def direction(self, bone, axis=(1, 0, 0), relative=None):
        """Bone-local axis measured in the component or another bone's rotating frame."""
        if isinstance(bone, Mount) or isinstance(relative, Mount):
            return self.transform(bone, relative)[1].apply(unit(axis))
        vectors = self.q[bone].apply(unit(axis))
        return self.q[relative].inv().apply(vectors) if relative else vectors

    def _reach_path(self, bone, frame, point, offset, axis, direction, ray):
        """Walk outward once, reporting optimistic bounds at each possible chain base."""
        lever = self.scale[bone][frame] * np.asarray(offset, float)
        if direction is None and axis is None:
            u, fixed, radius = None, np.zeros(3), np.linalg.norm(lever)
        elif direction is None or axis is None:
            raise ValueError("Provide both a bone-local axis and its component-space direction")
        else:
            u, v = unit(direction), unit(axis)
            axial = lever @ v
            fixed, radius = axial * u, np.linalg.norm(lever - axial*v)
        origin = np.asarray(point, float) - fixed
        length, b = 0., bone
        while b:
            pos = self.xyz[b][frame]
            delta = origin - pos
            if ray is not None:
                # Relax the free-roll circle to a ball swept along the positive sight ray.
                # No depth or axial roll can rescue a chain that falls short of this bound.
                distance = np.linalg.norm(delta - min(0., delta @ ray) * ray)
                nearest = max(0., distance - radius)
            elif u is None:
                nearest = abs(np.linalg.norm(delta) - radius)
            else:
                along = delta @ u
                nearest = np.hypot(along, np.linalg.norm(delta - along*u) - radius)
            yield b, length, nearest
            b = self.rig.parent[b]
            if b:
                length += np.linalg.norm(pos - self.xyz[b][frame])

    def reach(self, base, bone, frame, point, *, offset=(0, 0, 0), axis=None, direction=None, view=None):
        """Optimistic span check. Give component XYZ, or a pixel and view to permit any depth."""
        ray = None
        if view is not None:
            ray = _sight_rays(np.asarray(point, float) / view.size, view.frame, view.hfov, view.aspect)
            point = view.frame["translation_cm"]
        for b, length, nearest in self._reach_path(bone, frame, point, offset, axis, direction, ray):
            if b == base:
                return {k: round(float(x), 3) for k, x in (("span_cm", length), ("min_required_cm", nearest),
                                                         ("excess_cm", max(0., nearest-length)))}
        raise ValueError(f"{base} is not on the parent path of {bone}")

    def skin_point(self, marker, relative=None):
        """Track one Rig.surface vertex on the reopened native keys with linear skinning."""
        return sum(a["weight"] * self.point(a["bone"], a["local_cm"], relative) for a in marker["anchors"])

    def trace(self, bones, frames, *, relative=None, markers=None, digits=1):
        """Selected native keys as short axis rows. A supplied marker uses the skinned vertex."""
        indices = np.asarray(list(frames))
        if indices.ndim != 1 or indices.dtype.kind not in "iu" or np.any((indices < 0) | (indices > self.frames)):
            raise ValueError(f"Use integer native sample indices within 0..{self.frames}")
        rows = [f"cm in {relative or 'component'} frames " + " ".join(map(str, indices))]
        for b in ([bones] if isinstance(bones, str) else bones):
            axes = bones[b] if isinstance(bones, dict) else "xyz"
            points = self.point(b, relative=relative) if markers is None else self.skin_point(markers[b], relative)
            label = b if markers is None else b + ".skin"
            for axis in axes:
                values = points[indices, "xyz".index(axis)]
                rows.append(f"{label}.{axis} " + " ".join(f"{v:.{digits}f}" for v in values))
        return "\n".join(rows)

    def extent(self, bones, relative=None, axes=(0, 1, 2)):
        """Per-axis [min cm, max cm, frame of min, frame of max] over native samples."""
        out = {}
        for b in bones:
            points = self.point(b, relative=relative)
            out[b] = [[round(float(x.min()), 2), round(float(x.max()), 2),
                       int(x.argmin()), int(x.argmax())] for x in points[:, list(axes)].T]
        return out

    def drift(self, bone, start, end, offset=None, *, relative=None, axes=(0, 1, 2)):
        """Inclusive native interval. Peak displacement from first sample and range per chosen axis."""
        if not 0 <= start <= end <= self.frames:
            raise ValueError(f"Use an inclusive native interval within 0..{self.frames}")
        points = self.point(bone, offset, relative)[start:end + 1, :][:, list(axes)]
        d = np.linalg.norm(points - points[0], axis=1)
        return dict(peak_cm=round(float(d.max()), 4), at=start + int(d.argmax()),
                    min_cm=points.min(0).round(3).tolist(), max_cm=points.max(0).round(3).tolist())

    def loop(self, root=None):
        """Root motion plus residuals measured in the moving root's frame."""
        if root is None:
            root, = [b for b in self.xyz if self.rig.parent[b] is None]
        pos = self.xyz[root]
        steps = np.diff(pos, axis=0)
        axes = np.linalg.norm(steps, axis=1)
        inv = self.q[root][[0, -1]].inv()
        peak_pos, peak_rot = (0., ""), (0., "")
        for b in self.xyz:
            if b == root:
                continue
            p = inv.apply((self.xyz[b][[0, -1]] - pos[[0, -1]])) / self.scale[root][[0, -1]]
            q = self.local_q[b]
            peak_pos = max(peak_pos, (float(np.linalg.norm(p[1] - p[0])), b))
            peak_rot = max(peak_rot, (float(np.degrees((q[-1] * q[0].inv()).magnitude())), b))
        return dict(delta_cm=(pos[-1] - pos[0]).round(4).tolist(),
                    first_last_cm=steps[[0, -1]].round(4).tolist(),
                    step_range_cm=[round(float(x), 4) for x in (axes.min(), axes.max())],
                    worst_relative_cm=[peak_pos[1], round(peak_pos[0], 5)],
                    worst_local_deg=[peak_rot[1], round(peak_rot[0], 5)])
