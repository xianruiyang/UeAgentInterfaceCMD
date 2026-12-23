# T22 Sequence HJSON domain

Use a folder candidate to open a Level Sequence creation draft, or open a saved Sequence by package. Edit time range, bindings, tracks, sections and keys in the business files and save with `asset.apply`. Native track eligibility on a bound property or Widget Animation is available from `timeline.track_candidates`.

## Single-binding motion

For one dedicated Level Sequence and one native output use the optional animation dependencies and a public SDK connection. The helper prepares the same HJSON and submits the same operations described below.

```python
from uai import motion
rig = motion.Rig(client, definition)
print(rig.summary(selected_bones))
print(rig.joints(drivers))
clip = motion.Clip(rig, package_stem, actor, frames=intervals, fps=rate)
print(clip.scene())
clip.turn(joint, [v0, v1], span=(i, j))
clip.move(endpoint, [p0, via, p1], span=(k, m), ref=source, offset=anchor)
pose = clip.save()
print(clip.report(selected_bones, relative=source, supports=[(endpoint, k, m, anchor)]))
summary, details = motion.intersections(clip)
videos = motion.movies(clip, prefix, directions, center=center, height_cm=height,
                       frames=list(range(intervals + 1)), speeds=(1, .5))
```

* Use the package of an existing definition and optionally `mesh=` for a compatible mesh. `rig.frames` reads the entire `bones` collection from `asset.find` with `want="rules"`, `source="ue"`, `text="frames"` and the actual mesh selection. `rig.data` retains the limits and declared roles. `rig.xyz` and `rig.q` give component positions and rotations. Convert a reference component point to a local anchor with `rig.offset(bone, point)`.
* For a reference contact landmark, `marks=rig.surface(names, direction)` selects a dominant-weight LOD0 vertex per bone along a component direction. Check its `component_cm` and pass `marks[b]["offset_cm"]` as a rigid offset when appropriate. Unweighted helpers can lack an entry. `pose.skin_point(marks[b])` measures the same material point on native model keys from all its skin weights. Neither the rigid approximation nor a single vertex establishes contact over a whole patch.
* `rig.joints(names)` lists reference coordinates and positive axes in the reference component at the calibrated zero. The component axes are those of the parent's reference rotation times the zero and the calibrated joint basis. A scalar limit is a lock, two bounds describe an interval. A region couples axes. Resolve dynamic terms and cross-bone dependencies from the definition. This view does not solve or clamp a pose.
* `package_stem="/Game/Work/Take"` names LS_Take and AS_Take. Supply a unique editor actor name or its actual object reference. The sequence uses an inclusive interval `[0,frames]` and sets the new output sample rate to the display rate. Pass `loop_delta` for a cycle, either a component-space translation triple or a native Sequence-world transform. For a fixed binding the SDK maps the triple to world space at save time and passes component motion to the standalone playback scan. When the binding itself animates use the native Sequence workflow. Author the root trajectory as well.
* `turn` accepts reference-component rotation vectors in degrees or SciPy rotations, and builds a parent-local orientation. `joint` accepts calibrated coordinates. Read the native `reference_coordinates` for the joint's reference values. Supply a hinge angle, a ball vector in twist/swing_y/swing_z order, a rotation vector or an orientation quaternion according to the declared mode. The calibrated zero can differ from the reference. For absolute targets, `move` takes cm triples and `orient` takes xyzw or a SciPy rotation in component space or relative to `ref=bone`. A local offset addresses a marker on that bone. `weight` is per target channel.
* Each channel has its own schedule. One `transform` owns a shared position and orientation schedule. With no explicit name, different references, offsets, radii or weights on the same channel get distinct target names. Matching configurations reuse their channel. An explicit name identifies one target. Start with endpoints, add untimed values to shape the path and use `(display_frame, value)` for timed events. Use `hold_until` for a sustained ending. The returned action and `clip.intent` expose the native fields. `clip.scene()` resolves the editor binding and returns the actual skeletal mesh component and its world transform.
* Offset periodic channels with `clip.cycle([(0, v0), via, (t, v1), back], shift=frames)`. Untimed values follow their preceding event and the editor chooses their instants. For a series of timed events only, use a frame-to-value mapping. Include the event that shifts to zero, omit the repeated endpoint and author non-periodic travel separately.
* For automatic pose selection during a directed sweep, include `motion.sweep_residual(point, guide, (xyz, rotation), parent=(base_xyz, base_rotation))` in the candidate cost alongside path and contact errors. Supply matching N×3 candidate marker positions, intended path and driver origins in one fixed frame, with N component SciPy rotations per rigid frame. The marker can lie farther down the chain. The parent excludes inherited transport. Omit it for total carry. Each row penalizes backwards and lateral displacement in the guide interval, using both endpoint transports. Set `lateral` to scale cross-track error or `min_share` to ask for a minimum fraction of the planned step. Defaults are 1 and 0. Zero guide steps contribute nothing. Use the same mask and time grid across candidates. Divide rows by the interval duration for speed costs. Exclude counter-motion, braking and other tasks. The helper scores supplied poses without changing solver defaults or writing tracks.
* The intersection summary groups observed events by unordered dominant bone pair, including unresolved cases. `pairs` contains the first 16 groups as [bone_a, bone_b, count, peak_frame, longest_line_cm]. Read the full returned result for `more_pairs` and distinguish that from `omitted` in the native scan. Line length is not penetration depth.
* First save creates a dedicated pair. Later saves on that instance or `save(edit=True)` on an identically configured pair replace the binding's **entire** authored source, deleting omitted targets. For partial changes on a shared sequence, use the targeted native workflow below. `clip.summary()` reports author keys, model and compressed rates, setup, solve, apply and reopen. Solve is included in apply time. `rig.read(animation)` reads an existing saved model without resubmitting.
* For a short iteration readback print `clip.brief({tip:"yz"}, relative=base, supports=[(tip, i, j, offset)])`. Pass a list of bones for all axes. The support window is inclusive. Supply the same local marker that the contact used. Use `clip.report` for numeric arrays and full axis ranges instead.
* An edit with no source changes reopens the pair with `status="unchanged"`. Do not count it as a new solve. If the native output is identical even after a source change, an output write receipt and solver time may be absent.
* `clip.pin(bone, point, (start, end), offset=local_anchor)` authors a fixed position lock in component space. Supply `ref` for a bone or a native reference and `axes` for a subset of xyz. The local anchor defaults to the bone origin. Use separate intervals for distinct fixed material points. A rolling or sliding patch needs its own contact description.
* `clip.report(bones, relative=reference, supports=markers)` includes the full summary, selected extents and leading half-step motion changes as [bone, frame, score]. Each marker is (bone, first, last[, offset[, normal]]). Readback includes both ends. For a lock [i,k) compare i through k-1 and inspect the release from k-1 to k separately. At the final clip endpoint the left limit is used. Only the extents are relative to the chosen bone.
* Use `supports="pins"` for full xyz component pins at integer frames. Verify the saved `pin_cm` coordinates in component space before interpreting drift. A stationary point can still have the wrong target. With `supports=marks`, matching pins also report `skin_xy_z`, the peak horizontal displacement relative to the first point and the minimum and maximum component Z on native model keys, in cm. Check `manual_pins` separately, including moving references.
* Both pin shortcuts report `surface` on compressed playback, including half frames. Each sample projects all LOD0 vertices dominated by this bone onto the plane normal. The range of those minimum signed gaps can expose a crossing even when the selected point is stationary. This covers only the named bone's skin. For an arbitrary component plane use `clip.support(bone, first, last, offset, normal, surface_plane=point_cm)`. Rigid marker drift and gap remain relative to the actual first sample.
* `pose.point`, `pose.extent` and `pose.drift` measure model keys. For selected native sample indices use `pose.trace({tip:"yz"}, [i,j,k], relative=base)`. With `markers=marks` the rows follow the skinned vertices. Omit `relative` for component space. `clip.support` measures compressed poses including half frames.
* `motion.intersections(clip)` covers the full LOD0 clip at half-frame steps by default. For local iteration set `window=(i,j)` to include both boundaries. Events can extend outside the window and their reported peaks can change. Use the default full scan on the final saved version. The first result is a dictionary by default or text with `brief=True`. Both forms return the native evidence as the second result. Check coverage, omitted events and unresolved pairs.
* `motion.movies` renders the saved output once per view and writes silent MP4s under a project-relative prefix. Directions point from the center to the camera. Pass `component_space=True` to specify directions, center and any velocity relative to the bound mesh. By default explicit values are world-space. The implicit center and loop velocity are transformed by the actual component. Loops omit their duplicate endpoint. Other clips include the end. `velocity` can override linear camera travel in cm/s.
* For final review, play the same finished animation at normal speed from at least the front and side. Use `motion.movies(clip, prefix, [front, side], component_space=True)` with the mesh's actual axes. Keep these views free of overlays. Set `sequence_post_process=True` to reuse the active sequence camera's post-processing for any review angle. The receipt reports `sequence_post_process_applied` per frame when requested.
* For diagnosis add `debug=True` to `motion.capture` or `motion.movies`. Pass `debug=[bone_a, bone_b]` to select bones. The corresponding Level Sequence parameter is `debug_active_controls`. The marked anchors follow the playing mesh, including any control offset. Yellow means component or world space. Blue means a relative reference. A blue center and yellow ring mark both at one pixel. Camera space does not select the color. Supply the sequence with its authored source and matching saved output. The frame receipt has `active_control_counts` for visible world and local anchors and clipped anchors.

### Rigid markers and playback accessories

`v.align(points, pixels)` returns a new fixed view. Pair at least two separated component-space XYZ positions with their reference pixels in the active image. It solves a perspective least-squares fit for two translations in the image plane and one focal length. Viewing direction, depth and all motion stay fixed. Use independent features to check the result, then reuse that view for the shot. This does not recover a camera trajectory or infer 3D points from a single view.

For a visible rigid axis give `clip.observe(g, [(t0, near_xy, far_xy), (t1, near_xy1, far_xy1, hint_xyz)], v)` a mount and pixel pairs in the active image. Equivalently use a bone with `offset=` and `axis=` in bone-local space. Each row observes the near point and the signed bearing of the axis. This creates two ordinary soft targets, `camera_projection` and `direction`, with the same timing. Only the former uses the marker offset. Pass `None` for the time of an untimed intermediate passage. The optional `axis_weight` changes the direction weight independently. For different event times or partial occlusion, give the point and direction separate tracks. The unpaired `observe` call still only observes a point.

`v.bearing(origin, [dx,dy], hint)` accepts either the origin pixel XY or a component point XYZ. The pixel determines the same perspective ray at any depth. The optional 3D hint supplies only its signed component along this ray. Without a hint the axis lies parallel to the image plane. Pixel length does not cross-calibrate depth. Do not use an occluded segment or an end-on view to infer an axis. Compare both intended and saved endpoint projections before changing solver weights.

When no actor is given, `motion.Clip` uses the sole native SkeletalMeshActor in the current editor world after the frame query verifies the exact mesh. For multiple actors or a custom actor give its name or an explicit actor or component reference. Inspect `clip.scene()` before authoring.

A fixed control frame can be anywhere on a rigid attachment. Set `g=motion.Mount(bone, local_cm, local_xyzw)` or calibrate with `g=rig.mount(bone, origin, axis, side)` in the skeleton's reference component pose. The two nonparallel directions define +X and the positive Y half-plane. Compose another offset with `control=g.at(point_in_g, rotation_in_g)`. The result stays local to the original bone. For separately timed channels, use `g.offset(point)` with `move` and `g.aim(axis, side)` with `orient`.

```python
poses = [motion.frame(p0, q0), motion.frame(pm, xm, ym), motion.frame(p1, q1)]
clip.transform(control, poses, (start, end), timing=dict(profile="beta", accel_frames=up, brake_frames=down))
pose = clip.save()
centers, turns = pose.transform(control)
```

Positions and rotations describe the control itself. Use component space by default, or pass a bone or Mount as `ref` and read back with `relative=ref`. A fixed position can turn in place. Each segment follows the shorter rotation, so add an intermediate orientation to disambiguate half turns and longer spins. The built-in path uses one arc length with differential `ds²=|dp|²+radius_cm² |dθ|²` in cm and radians. The radius defaults to the larger of 1 cm and the bone-local offset length. Choose a working radius for a control near the pivot. It affects timing. In formula IK the default angular weight is `weight * max(1, (d/L)²)`, where `d` is the bone-local offset length and `L` is the solver group’s reference length (median nonzero reference bone length, with a 0.1 cm floor). This balances angular error against displacement at a long offset. Set `orientation_weight` to override the angular weight directly, independently of `radius_cm`. All three optional parameters must be positive. A timed via constrains both projections. Use `carry` or `stop` at boundaries. Speed, acceleration and braking limits apply to combined travel. For a separate vector handoff, normal acceleration limit or external single-channel provider, author the two channels independently.

Read `clip.motion.get("transform_passages", [])` on an applied solve for the requested display frames by target, span and action. The reported radius and `arc_peak_cm_s` describe the shared clock. The two `segments` rows for the same authored path give separate `sampled_plan_peak_speed` and `plan_to_native` observations in cm and degrees, with rates per second. Review playback on both sides of fractional passages. These observations sample the native grid and selected half frames. The integer events in `clip.key_errors()` alone do not cover untimed knots.

Use `clip.direction(bone, keys, axis=g.axis(), ref=other)` for a directed axis with free roll. The axis is bone-local. Each key supplies a nonzero direction in the component or named reference. Use a noncollinear via direction for a half turn. This writes a distinct `position.mode="direction"` channel, so it can accompany a positional goal. Measure the result with `pose.direction(bone, g.axis(), relative=other)`. After saving, `clip.key_errors()` returns per-channel peak errors and frame indices for full position (cm), direction and orientation (degrees) at integer key events. It uses reopened model tracks and supports component or simple same-binding bone references. Check untimed passages, subframes and compressed playback separately.

Use `v=motion.View(direction, center, height_cm, (width, height), distance)` for a fixed component-space camera looking from the specified direction with Z up. Give `clip.observe(bone, pixel_keys, v, offset=marker)` upper-left image coordinates. It emits ordinary `camera_projection` goals. `v.project(pose.point(bone, marker))` measures pixels, with undefined results behind the camera. `clip.key_errors()` reports normalized image-plane distance times 100, and a separate count and first frame for behind-camera keys. Pass `v` as the third argument to `motion.movies` to reuse this view with an upright unit-scale component. Observe an independent view too. A single image cannot decide depth or roll.

`pose.reach(base, bone, frame, point, offset=marker, axis=local_axis, direction=aim)` compares an intended component-space marker and aim with the saved chain. With roll free the possible endpoint origins form a circle about the aim. The distance from the measured base to this circle is compared with the sum of the actual segment lengths. Omit both axis and direction for a sphere. Positive excess is conditional on that base, scale and segment lengths. Zero excess does not establish joint feasibility.

Supply a pixel as `point` and add `view=v` to admit every positive depth along its sight ray. For an offset with axial component k and transverse radius r, subtract k times the requested unit direction from the camera origin. The distance from the chain base to this shifted ray minus r, clamped to zero, is a lower bound. It relaxes the free-roll circle to a ball. A positive excess still rules out exact coincidence at the saved base. With no aim, use the full offset radius and zero shift. The check does not move bones, reject poses or treat a guessed camera as ground truth.

For timed integer projection keys, `clip.key_errors()` reports `screen_chain_gap_cm` at the furthest upstream base still short of reach. It uses the direction only for a unique component-space aim on that bone at the same event. Multiple or relative aims leave the direction free. Inspect the frame, calibration, upstream motion and support before increasing tracking weights. These distances refer to the authored target and measured chain, not the source performer's bone lengths.

Pass `attachments=[g.box(center, dimensions), g.mesh(path, center, scale=scale)]` to `motion.capture` or `motion.movies`. Use mount-local centers and full box dimensions in cm. Meshes may supply an extra local `rotation` (xyzw or SciPy Rotation). Raw entries take `bone` (bone or socket), `mesh` (object path) and optional local `translation_cm`, `rotation_xyzw`, `scale`. They only follow the saved playback during capture. They do not create object tracks or participate in IK or intersection checks.

## Native bone authoring through the SDK

Use a connected `client`. The examples take the project's actual content folder, package paths, skeleton and mesh object references, binding name and bone name as inputs. Create a new definition at an unused package path. For an existing definition, open it by package.

**Ordinary animation follows per-bone curves.** For a new Level Sequence, first apply its scene bindings and reopen it. Then submit `animation.hjson` with any new AnimSequence creation drafts. An unresolved new sequence now reports `animation_sequence_unavailable` on the animation field. Keep the animation draft while establishing the binding. Choose the skeleton definition and author independent action spans and key poses. Add only the required timing, follow and contact constraints. Keep `physics_scene` absent and `auto_avoidance` omitted or false. A calibrated mesh requires no scene. Check `motion_solver` in the draft capture's `bone_preview_coverage` and in `readback[].result.motion[]` after apply. `formula` denotes curve playback and constrained IK. `surface_relations` denotes the kinematic relationship path. `archived_physics` identifies a legacy dynamics request. Check the entire batch if the result used a different path.

```python
from pathlib import Path

def payload(result):
    result.raise_for_error()
    return result.payload

def creation(asset_type, name, inputs):
    choices = payload(client.asset.find(at={"folder": folder}, want="addable", text=asset_type, template=True))["items"]
    candidates = [x["create"] for x in choices if "create" in x]
    selected = candidates[0] if len(candidates) == 1 else next(
        choice for choice in candidates if choice.get("type") == asset_type)
    request = {**selected, "inputs": inputs} if inputs else selected
    return payload(client.asset.open(at=name, create=request))

definition = creation("SkeletonDefinition", definition_package,
                      {"skeleton": skeleton_ref, "target_mesh": mesh_ref})
definition_file = Path(definition["draft"]) / definition["file"]
```

Edit the real bone entries in that `skeleton-definition.hjson`. Use the actual parent and available components from `rules` and `relations`. For a definition shared by compatible meshes, omit `target_mesh`.

For a new asset select the directory in `client.asset.apply(drafts=[definition["draft"]])`. For a saved definition select the returned file. For a fresh Level Sequence obtain its folder candidate first. Keep the returned type, which may be localized. Omit `inputs` for a candidate requiring none. Put the actual binding in `movie_scene.hjson` and apply its directory. For a saved sequence, use the file returned for the intended edit.

```python
hits = payload(client.asset.find(at=sequence_package, text=bone,
    where={"kind": "bone", "binding": binding}, source="ue", want="existing"))["items"]
address = next(h["at"] for h in hits if h["at"]["key"] == ["bone_animation", binding, "bones", bone])
opened = payload(client.asset.open(at=address))
source = Path(opened["draft"]) / opened["file"]
# In this file, set bone_animation.<binding>.skeleton_definition and range
# on the chosen binding before asking for its first target. Preserve other entries.
seed = payload(client.asset.find(at=address, want="rules", source="draft",
                                 text="target", select={"channel": "position"}))["rule"]
```

Merge the returned map `seed["entry"]` at `seed["into"]` in the file. Its outer key names the target. Give each span its range in display frames. A new output AnimSequence directory and this sequence file can be selected together. Keep generated keys and choose a readable target name. The seed is a component-space **reference pose**. Set the intended reference and local anchor, then sample at the entry frame. An observed pose provides `value`. When the draft needs a solve, `base_value` gives its starting pose and `state` is `pending`. For a full frame select `{"channel":"transform"}`. `target.frame` holds the fixed bone-local transform. Each `transform.active.<span>.actions.<action>.keys` entry stores `value` with both `translation_cm` and unit `rotation_xyzw` in the chosen reference, and optional `at`. Omit interior times for automatic scheduling. A single transform target supplies both `position` and `orientation`. Keep independent requests under separate names. Scale has its own channel. Query `motion_analysis` with `where={"view":"intent"}` for the two projections and their common planned `passage_frames` before the live handoff.

<details>
<summary>Archived authoring examples for physical participants and motor intents</summary>

Skip this section for formula motion. Even an empty `physics_scene` selects dynamics. A drive group, effort request, explicitly enabled avoidance or a physical-only intent can also select this path.

The rig already enters the shared scene through `bone_animation`. Bind each additional object once on the same Sequence. A target that only refers to a binding does not make it a simulated object. In the example, `prop` is the Sequence binding alias as returned by the SDK.

```python
def participants(want):
    return payload(client.asset.find(
        at=sequence_package, where={"kind": "participant"}, want=want,
        source="draft", **({"template": True} if want == "addable" else {})
    ))["items"]

item = next((x for x in participants("existing") if x["name"] == prop), None)
if item is None:
    item = next(x for x in participants("addable") if x["name"] == prop)
    print(item["into"], item["entry"])  # merge this one entry in animation.hjson
spec = payload(client.asset.find(
    at=item["at"], want="rules", source="draft"
))["rule"]
print(spec["known_binding"], spec["resolved"], spec.get("object_hint"))
```

The generated entry puts `{base:"free"}` under its alias in `physics_scene.participants`. Omit an unnecessary `output` on the prop to use that binding. A known alias may lack a resolved actor or template in this world. Check collision geometry, mass and material, including the skeleton definition for a rig. Use `source="ue"` for the saved source and `source="draft"` for the merged edits. A fixed base or a prescribed path can supply outside support. Use them only when intended.

For a reusable definition query `rules` on its individual bones for `frame.reference_component`, `frame.reference_local` and the authored physics. An omitted animation base starts from reference. Select `base:{source:"sequence"}` for incoming motion. For explicit initial conditions use `physics_scene.initial.<alias>`. Use the same field query at `["physics_scene","fields"]` for local or distributed force, torque, gravity and impulse inputs. One scene covers both sides of the interaction. For overlapping gravity replacements, set `priority` to an integer (default 0). The highest priority applies to each shared mass fraction. Tied values average over the overlap. `coverage` runs from zero to one on each part. Check each source’s `delta_p_ns` and `delta_l_world_nms` in the `fields` readback.

To override the prop's native material, merge measured dimensionless values at `physics_scene.participants.<alias>.material`. For example, `{static_friction:0.8,friction:0.64,restitution:0}` models higher resistance to starting slip than to continued sliding. Neither coefficient creates adhesion. Check the actual combined coefficients. Compare a lighter and a heavier object or two materials with the same drive to isolate the cause of a release. Nonzero `cone_excess_ns` and `sliding_cone_excess_ns` report impulse outside the static and sliding disks. `friction_dual_gap_j` measures the remaining slip mismatch. Inspect all three independently, especially at zero kinetic friction.

### Start from the bound definition

Set `skeleton_definition` and the binding's display-frame `range` first. To examine a stored set, site, region or actuator, query its actual name in `skeleton-definition.hjson`. Use the definition package as root. Query the target container on the Sequence for a ready-to-edit entry. The signed member map is read from the definition on that binding.

```python
# sequence_package and binding are the queried Sequence and its skeletal alias.
targets = {"root": sequence_package, "file": "animation.hjson",
           "key": ["bone_animation", binding, "targets"]}
help_row = payload(client.asset.find(at=targets, want="rules",
    text="intent", source="draft"))["rule"]
items = payload(client.asset.find(at=targets, want="addable",
    text="local_axis", template=True, source="draft"))["items"]
for option in items:
    print(option["name"], option["unit"], option.get("resolved"))
```

Select the matching `item` from `items` by the returned `name` and signed axes. Merge only its `entry` at `into` in the draft. Query `site`, `region`, `motor_fraction` or an actual name for other candidates. A zero key is an active request throughout its span. Change the values and times before preview. With a group, inspect each member's direction and the returned unit. For members needing independent timing, supply the entire replacement span. If the two limbs perform different motions, author separate entries.

```hjson
{
  set_Jaws_close: {
    set: "Jaws",
    relation: {
      kind: "local_axis", axis: "close",
      active: { one: {
        range: [0,30], actions: { move: {
          range: [0,30], keys: [{at:0,value:0},{at:15,value:20},{at:30,value:11}]
        }}
      }}
    },
    overrides: { b: {
      weight: 0.7, active: { one: {
        range: [5,25], actions: { move: {
          range: [5,25], keys: [{at:5,value:0},{at:15,value:20},{at:25,value:11}]
        }}
      }}
    }}
  }
}
```

This example needs the alias `close` on both members. The evaluated pair may be `+ArmA.angle` and `-ArmB.angle`. Keep both angle keys positive in the shared convention. The source stays compact on reopen. Use the name returned for the actual draft. To see requests before the solve:

```python
at = dict(targets, key=targets["key"] + [item["name"]])
actions = payload(client.asset.find(at=at, source="draft", want="rules",
    text="motion_analysis", where={"view":"intent","frame":11}
))["rule"]["motion_analysis"]["actions"]
for action in actions:
    print(action.get("member"), action["key"])
```

Use the source key including `overrides` when present. Inspect the physical response after a real preview. A site can carry a position and an orientation separately. Use `relation` on its own request for a surface distance, aim, speed or effort. `force` and `torque` here consume joint capacity. An independent world or local force belongs in the scene. A group with independent axes is distinct from an actuator that shares a transmission.

</details>

### Request a surface relationship

After selecting the skeleton definition, actual sets, binding and range, query the relation container in the current draft. Choose an entry by its two sides as well as its pattern.

```python
at = {"root": sequence_package, "file": "animation.hjson",
      "key": ["bone_animation", binding, "relations"]}
items = payload(client.asset.find(at=at, source="draft", want="addable",
                                   text="interleave", template=True))["items"]
# first_set and second_set are existing names from this definition.
hit = next(i for i in items if i["into"]["key"] == at["key"]
           and any(r["pattern"] == "interleave"
                   and r["from"] == {"set": first_set}
                   and r["to"] == {"set": second_set}
                   for r in i["entry"].values()))
entry = hit["entry"]
name, spec = next(iter(entry.items()))
spec["hold"] = [33, 54]  # this example assumes a binding range of [0, 84]
```

Merge `entry` at `hit["into"]` in the HJSON draft. Use the chosen order as returned by the query. Keep unrelated entries. On a later edit, change that entry's timing in place. Query the address with `want="existing"` for the expanded selection. `fit` asks surfaces to meet without weaving. For a moving object in the ordinary workflow, author the object trajectory and the relative motion of the other parts. A relation requiring a dynamic response uses the archived path.

Submit the edited draft with its selected animation output. For a pose, select the generated asset and binding in `readback[].result.motion[]`. Read its `relation_review` for decoded coverage, drift and timing.

<details>
<summary>Archived physical relationship response</summary>


```python
binding_at = {**at, "key": ["bone_animation", binding]}
def physical(query, **options):
    rule = payload(client.asset.find(at=binding_at, source="ue", want="rules",
                                     text=query, **options))["rule"]
    return rule["physical_response"]

report = physical("physical_response")
print(report["phase"], report["relation_response"].get("last_physical_sample"))
sample = physical("physical_replay", where={"frame": requested_frame})["state"]
print(requested_frame, sample["frame"])  # use the recorded time for its forces
```

These calls assume a recorded physical response for this relationship. A relationship cannot hold a free object in place by itself. Reopen the resulting bone and object motion at matched times. Compare the actual supporting area and load before assessing relative slip or adjusting the friction model.

</details>

### Author the intended motion

To constrain only what the source shows, change the template query's `text` to `direction`, `axis_range`, `distance` or `camera_projection`. For point contact and motion on a plane, use `touch`, `avoid`, `slide`, `roll` or `release`. Each result includes its own `into` and `entry`. Use each target's own `reference.frame` to calibrate the actual marker or lens. A generated camera centres the reference pose for illustration only.

When exact material correspondence matters, use an optional contact guide. For surface coordination use `text:"patch"` at the same bone rule entry. Place the returned group in `contacts`. Choose a moving bone, a rigid mesh binding or a calibrated frame as the other side. Use the same reference for branches sharing a part and the actual reference of each moving part for articulated props.

```hjson
{
  mode: "patch"
  range: [6, 32]
  from: { bone: "branch_a" }
  target: { binding: "moving_part" }
  from_lod: 0
  target_lod: 0
  fade_in_s: 0.12
  fade_out_s: 0.10
  clearance_cm: 0.5
  pairs: {
    anchor: { from_cm: [2, -1, 0], target_cm: [0, 4, 1], direction: [0, 1, 0] }
    pad: { from_cm: [5, -1, 0], from_surface_bone: "branch_tip", response: "fit" }
    flank: { from_cm: [3, -2, 1], response: "outside", gap: 0.02 }
  }
}
```

Replace the example bindings and coordinates. One anchor permits rotation. To retain a grip through a turn, use at least three well-spaced, non-collinear pairs of named material points with matching order. For two branches on the same skeleton, set `target.binding` to its own alias and `target.bone` to the other branch. Use `stick`, `slide` or `avoid` with calibrated `target_cm` there. The last two need an outward target-local `direction`. A direction is also required for a signed `gap` or a positive `clearance_cm` on a fixed pair. Per-pair `*_surface_bone` selects a skin region without changing the coordinate frame. Omit a side's LOD to use just its local anchor.

`fit` and `outside` query the rigid mesh's nearest surface at each sample. They can change face, so do not use them alone to infer grip stability. Use `weight` within a set and `strength` between sets. Check `soft_contact_readback[].native.engaged` for gap and drift, `native_engaged_patches` for joint coverage and worst error, and the visible surfaces at approach, hold and release. A missing normal comparison indicates insufficient orientation evidence. Ordinary avoidance and hard locks are independent.

For a region, set `from_lod` on the group and `support_cm` on a `slide`, `fit`, `avoid` or `outside` pair. It gives the selection radius on the reference skin, in cm. The first two responses also close a positive gap. The last two only resist penetration past the specified gap. Read `from_support_samples` and `target_support_samples` where available. A count of one samples just the centre. The leading support can switch, so only fixed material correspondences establish grip. Coarse reference faces can supply extra interior samples on rigid nearest-surface queries. Keep the full mesh review for unmeasured points. A positive requested gap gives measured one-sided guards and rigid closest-surface pairs extra soft resistance within its inner half. At zero gap the extra resistance applies only across the boundary. A signed negative request has no extra term. These are soft costs.

Skin hints select the nearest part of a triangle on which the chosen joint has at least as much interpolated weight as any other joint. `*_skin_share` describes that weight at the centre. If no such region exists, `*_secondary_only` marks the fallback to a supported seam. Verify `*_snap_cm` before tightening a group. All influences contribute to the moving point.

For an explicitly guided patch, inspect `native.capture` at the same engaged instant on each guide. A rotating rigid target reports `target_face`. A plane reports `tangent_cm` in addition to `signed_cm`. Large tangent separation makes the correspondence unsuitable even at zero normal gap. Copy selected `capture.pair` objects into `pairs` with the same local frames and LODs, then set their relative weights and release times. Confirm complete native coverage and check the worst point, drift, degeneracy and normal reversal. Do not use a changing nearest face to certify a fixed attachment.

Compare `native.engaged.selected_distance_cm` with the normal distance and, for paired normals, `tangent_offset_cm`. A stationary lateral miss can have zero `tangent_drift_cm`. When both sides use finite support the selected extrema can be far apart tangentially. Inspect the actual regions before using a captured pair.

Check the output clock before raising `grip`. In each `native_engaged_patches` group compare `key_error_cm` and `between_keys_error_cm`. Where both adjacent native samples exist in the hold, `from_chord_cm`, `target_chord_cm`, and `relative_chord_cm` measure world-space departure from the linear chord for each side and for the relative vector. Compare `samples` and `at_s`. Large relative curvature with small sampled key errors calls for checking the two tracks and their sampling, including compression and moving references. Do not compare two independent maxima as if they were simultaneous.

For a rigid mesh target, set `review_mesh: true` on any patch with `from_lod` and `target_lod`. The published `motion[].native_mesh_reviews` combines the requested times for equal bindings and LODs. Check `complete == measured == scheduled > 0` before interpreting `crossing_samples`, `containment_samples`, `coplanar_samples` and `touch_samples`. For crossings inspect `first_crossing_s`, `last_crossing_s`, `peak_at_s` and `peak_by_bone`. The latter gives the dominant skin weight and both local coordinates at a representative segment for each involved dominant bone. Use them to check or refine the actual support region. Empty space also has no crossings. Check the held distances independently. Keep mesh review off for iteration unless that result will change the next edit. It runs after solving and counts toward the returned elapsed time.

```python
role_at = {**address, "key": ["bone_animation", binding]}
analysis = payload(client.asset.find(at=role_at, want="rules", text="motion_analysis",
                                     source="draft"))["rule"]["motion_analysis"]
local = payload(client.asset.find(at=address, want="rules", text="motion_analysis",
                                  source="draft", where={"frame": display_frame}))["rule"]
```

Read the authored interval and source key first. Convert source-video time to the cropped Sequence display clock. Inspect the actual output at the same instant across the plan, candidate and playback. `soft_contact_readback` measures the markers and their tangent, independently of actual mesh crossings.

```python
for item in payload(commit).get("readback", []):
    for motion in item["result"].get("motion", []):
        for unit, metric in motion.get("motion_analysis", {}).items():
            if isinstance(metric, dict) and "matched_loss" in metric:
                loss = metric["matched_loss"]
                print(unit, loss["native_points"], loss["points"], loss.get("worst_native"))
```

Use the completed apply reply for `commit`. Compare `key_to_plan` at the authored key, `candidate_error` against the same plan and `candidate_to_native` at that exact time. When present, `largest_retained_increase` identifies the versions and source whose error grew. The component, contact and surface observations are clues for inspection.

Scan the current AnimSequence after publishing or merging. Use a package path for `sequence` and a mesh object path for `mesh`. This includes branches without authoring targets.

```python
def scan_motion(sequence, **options):
    return payload(client.asset.find(at=sequence, source="ue", want="rules",
                                     text="motion_analysis", where={"motion": options}))["rule"]["motion_analysis"]

report = scan_motion(sequence, skeletal_mesh=mesh)
for peak in report.get("whole", {}).get("component_cm_s", {}).get("short_reversal", [])[:1]:
    t = peak["s"]
    detail = scan_motion(sequence, skeletal_mesh=mesh, bones=[peak["bone"]],
                         range_s=[max(0, t - 0.05), t + 0.05], raw=True)
    print(detail.get("detail", detail.get("unmeasured")))
```

For a specific bone, `roles.active_actions` describes the requested motion of the marker. `roles.component_spans` describes the joint's local coordinates. A marker can have an active target while its joint retains default follow stiffness. An observed overlap with a retained coordinate alone does not prove a conflict. Use the report's `sources` list with that report's `source_id` to locate the action and key.

```python
target_at = {**address, "key": ["bone_animation", binding, "targets", target_name, "position"]}
sample = payload(client.asset.find(at=target_at, want="rules", source="draft",
                                   where={"frame": entry_frame}))["rule"]["sample"]
entry_value = sample["base_value"] if sample["state"] == "pending" else sample["value"]
```

Add `timing.limits` to the action to bound its target path, or `response` to a named `bones.<bone>.<component>.follow` interval to calibrate its motion. For a locked palm or foot add a named contact with `from`, `target`, `lock`, and `range`. A `rules` query at its exact `contacts.<name>.from` and `where={"frame": frame}` reads the actual endpoint and available geometry on the selected playback binding. To compare two bindings or frames, retain both addresses and time coordinates. The Plugin's `docs/active/t22_sequence_domain.md` describes fields, their units, defaults and native coverage.

Use `bone_animation.<binding>.auto_avoidance` only when reproducing a legacy avoidance request. It defaults to false. For formula motion, author the approach, closure, shared motion and release. Inspect the actual contact regions and relative motion. The independent detector reports crossings without modifying the controls.

Use `animation.sequence.surface_intersections` separately on a saved animation to locate self-intersections. Supply `sequence`, `skeletal_mesh` and `lod`, optionally `start_frame`, `end_frame` and `step_frames` (use `0.5` for half frames). The query reads the selected samples without modifying any keys. Check other objects separately at the same playback times. No solver observations means no evidence of clearance.

<details>
<summary>Archived dynamics tuning and timing</summary>

For a marker-free grasp, author the approach, closing, sustained inward effort and release. Use soft relative targets or a signed `drive` on a follow span. `rest:"entry"` with `stiffness` tends to hold the entry pose. A squeeze under load needs an inward request and enough actuator capacity. A clearance objective does not attach the body. Let a free object slip if the available friction cannot support it.

When motors sharing a spatial measurement need a common response, set `physics.task_response` in the skeleton definition. Choose `linear` for metric points and distances and `angular` for rotations and unit directions. Either member can be omitted. Use `{k,d}` in SI or `{frequency_hz,damping_ratio,effective_mass}` with the matching mass or inertia. Inspect the resolved gains with `asset.find` on `skeleton-definition.hjson`, key `["physics","task_response"]`, `want:"existing"`, `text:"task_response"`. The same gains apply before distribution to the permitted motors. Local targets and effort limits keep their own calibration. Compare real pressure, object motion in each branch frame and accumulated material travel after reopening.

For a compact result query `asset.find(at=at, source="ue", want="rules", text="physical_response", where={"view":"drive","range":[5,25]})`. Read `rule.physical_response`. The path narrows the drive view. On the binding, select `summary`, `contacts`, `motion` or `timing` as needed. Check which attempt produced it, the covered times and whether the source changed. Inspect force saturation, response and losses separately. In a hold compare simultaneous load, motion in the moving frame and tangential slip of actual material. For CPU costs separate worker time, earlier history restored and actual recomputation, native group write, save, and both opens. Last-attempt or partial data cannot stand in for a successful apply. Use `text="physical_replay"` with `where={"frame":f}` for an available physical snapshot.

In `rule.physical_response.contacts.pairs`, use the two binding aliases to isolate the exchange with the object. Add the signed `normal_on_b_ns` and `friction_on_b_ns` vectors for side B. Reverse both on side A. Add all other impulses and compare with the measured change in momentum over the same interval. `rolling_normal_ns` belongs to the normal total, so never add it twice. A pair with `loaded_s` equal to zero may record an endpoint arrival without sustained support.

For a persistent load, compare the normal equation and the actual velocity using `contacts.normal_peak` in the full, unfiltered report. `support_ns + impact_ns` gives the accepted normal impulse for this witness. Compare `rate_m_s` with `signed_error_m_s` to distinguish absolute speed from the row defect. The error includes compliance for a pressure surface. `at_s` is the start of the step. `seed_ns` is only an initial value. Keep `unverified_peak_ns` (unbounded prior estimate) and `transferred_peak_ns` (limited estimate) out of the momentum total. Compare `trial_outcomes.support_balance` with `impact` and `switch` to separate reaction-balance retries from first contacts and mode transitions.

To inspect a layer, use `want="rules"` on the definition at `["physics","layers",layer_id]`. The region selects physical material. `cover` removes a proven duplicate over its declared side, while `attached` reuses the body's real joints and inertia. A `deformable` layer adds independent mass via `elements.kg_m2`. Set the membrane and bending moduli in `stretch_n_m` and `bend_nm`, the viscous relaxation time in `relax_s`, and a positive `anchor_n_m` when using support patches. A `boundary` consumes prescribed world positions. Only that mode reads `physics_scene.participants[alias].surface_samples[layer_id]` with the exact `render_version` and ordered `samples` containing display time `at` and a `world_cm` triple per node. Supply the full span. Do not write a second kinematic path for an inertial surface.

In the `motion` view, inspect `layers[alias][layer_id]` for force feedback, missing coverage, and native playback. In `timing`, check `history.recomputed_steps`, `history.reused_steps`, `trial_outcomes`, and the optional `controller`. The timing range selects intersecting buckets with their full measured cost. `replayed_steps` counts the independent verification run, which is separate from candidate work. For an intentional verification set `physics_scene.verify_replay` to true. Compare `max_replay_error` and `replay_max_impulse_difference` against the measured trajectory.

</details>

Select only the files to apply. With no `output`, the authoring file alone saves the source. An existing output is selected by its package and explicit native `start_frame`. For a new output, call `creation("Animation Sequence", output_package, {"skeleton": skeleton_ref})`, set the binding's `output.anim_sequence` to that package, and add the returned creation draft to `selected`. Include any new definition referenced by this batch.

```python
selected = [str(source)]  # append new creation drafts when applicable
# Optional full validation can solve the entire window. For local edits,
# go straight to capture and skip the full check.
# client.asset.apply(drafts=selected, mode="check").raise_for_error()

preview = client.capture.image_execute(
    subject_ref="capture-subject:asset:" + sequence_object_ref,
    policy_id="policy:image-capture:level-sequence/v1",
    parameters={"draft": str(source.parent.resolve()), "frames": [entry_frame, entry_frame + 0.5]},
)
preview.raise_for_error()
if preview.operation is not None:
    preview = preview.operation.finish()
preview.raise_for_error()
if preview.payload.get("lifecycle_status") != "native_exited_success" or not preview.payload.get("cleanup_complete"):
    raise RuntimeError(preview.payload.get("diagnostic", "Capture did not finish and release the preview"))

saved = client.asset.apply(drafts=selected)
receipt = saved.payload
```

A frame query can return a pending draft and its base pose. Use the Level Sequence capture above with `frames=[frame]` for a solved preview. Saving a binding without `output` keeps its authored intent. A referenced authored binding can participate in another binding’s joint solve without acquiring an output.

For a matching centred perspective view, `frame` below is a frame from the capture receipt and `target` is the `camera_projection` entry. Check `frame["camera_source"]` and framing before using the camera for a reference shot.

```python
if frame.get("camera_projection_supported"):
    target["reference"] = frame["camera_reference"]
    for field in ("camera_hfov_deg", "camera_aspect"):
        target["position"][field] = frame[field]
```

Reuse the operation handle for progress, cancellation or reconnecting. Resubmission starts a new operation.

In a bone target's `position`, `orientation` or `scale` channel, author `active.<span>.actions.<action>` with independent time ranges. A single key holds from onset. With several keys the two ends default to the action bounds. Omit `at` on shape-only waypoints. Give the last key an earlier time or finish the last action early to hold its relative target through the remaining active span. Leave gaps between active spans for follow motion. Adjacent actions inside a span share a boundary. Use matching poses there. Default formula playback carries compatible achieved motion across adjacent exact goals. Set the outgoing action's `handoff:"stop"` for an intentional stop. For a shaped rise, cruise and brake, select `timing.profile:"beta"` with `accel_frames` and `brake_frames` measured in display frames. Check the saved bone tracks for actual speed and holds in the chosen reference.

Use `bone_animation.<binding>.output.loop_continuity: true` for an intended cycle. Query the field with `asset.find(..., want="rules", source="ue")`. It defaults to `false`. To advance the cycle in Sequence world space, supply `output.loop_delta` with `translation_cm`, unit `rotation_xyzw` and positive `scale`. The default for a requested cycle is identity. A delta alone requests diagnostic readback. Measure position and velocity at the seam after accounting for the requested travel. Contact transitions, impacts and changes of reference can affect the result. For a default action covering the whole cycle, closed orientations and positions share the incoming and outgoing tangent. This also supports a translating cycle with matching position offset and identity rotation and scale. Two position keys suffice for uniform travel. A dwell or reversal still stops. Explicit timing, handoff, custom models and partial actions keep their own timing. Residual motion and coupled IK use the constrained end fit. Compare actual speeds on both sides with mid-cycle speeds. Both sides can agree at zero and still cause an unintended stop. A real mismatch can remain.

Inspect individual issues and their `at` before raising a failed result. A checked draft can still have a pending solve. For publish failures, record the contact axis or target, native time, measured error, actual tolerance and saved status per asset. `incomplete` can accompany a partially saved batch. `applied` with `draft_refresh_pending` means the native write succeeded. Reopen the same workspace when the obstruction clears. `unchanged` preserves the original assets. SDK `asset.apply` waits for the original terminal result when solving is deferred. A low-level call returning an operation can be finished or recovered via its original handle. After a timeout, check that operation and the persisted state before submitting again. UE can service other requests during pure computation. Native evaluation, compression and persistence can still occupy the Game Thread.

<details>
<summary>Inspect an archived physical run</summary>

After applying, inspect the binding's physical response. Request playback evidence for a measured time only if needed.

```python
role_at = {"root": sequence_package, "file": "animation.hjson",
           "key": ["bone_animation", binding]}
def physical_report(name, **kwargs):
    return payload(client.asset.find(
        at=role_at, source="ue", want="rules", text=name, **kwargs
    ))["rule"].get("physical_response")

response = physical_report("physical_response") or {}
print(response.get("phase"), response.get("sources"))
for pair in response.get("contacts", {}).get("pairs", []):
    print(*(pair.get(k) for k in (
        "a", "b", "static_friction", "friction", "normal_ns", "friction_ns",
        "loaded_s", "longest_s", "sticking", "sliding", "slip_m_s")))
replay = physical_report("physical_replay", where={"frame": frame})
```

Confirm the run and time coverage. A missing trace or uncovered span cannot establish zero slip. Impulses are in N·s. The scalar columns sum magnitudes. Use `normal_on_b_ns` and `friction_on_b_ns` for the vector balance on side B and reverse both signs on side A. Include all other pairs, external forces and gravity. Compare this with mass times the observed change in velocity. Inspect actual loaded duration and material slip. Contact counts alone cannot establish a successful grasp.

</details>

Inspect `receipt.get("readback", [])` and reopen the animation and the Sequence. Confirm the planned ranges, the source targets and native tracks. Evaluate the same times after compression, including support transitions and half frames. To run an independent review on the saved animation, pass the real object references and LOD.

```python
report = payload(client.animation.sequence_surface_intersections(
    sequence=animation_ref, skeletal_mesh=mesh_ref, lod=lod, step_frames=0.5))
print(report["crossings"]["event_count"], report["coverage"]["sample_count"])
print(report["coverage"].get("timing_seconds"))
```

Use native frame numbers for `start_frame` and `end_frame`. For long animations use contiguous ranges with shared endpoints. Check coverage on both sides of each boundary and avoid counting shared events twice. Inspect witnesses and adjacent-fold exemptions in context. For timing, separate submit through save and reopen from the independent mesh review. Record pose solving, conversion, compression and readback separately where available.

To check a release, use `animation.sequence_pose_sample` on the reopened output at the last driven key and several native ticks on both sides. Measure the same joint relative to the same reference and compare signed displacements over equal time intervals. Zero follow stiffness still permits motion from incoming motion, parent transforms, other branches and joint limits. A return toward rest can reverse a moving joint as soon as the drive ends.

For `animation_bone_hard_conflict`, read the two named constraints and their separation at the reported time. The position certificate compares two explicit anchors on one fixed-length chain with its reachable distance bound. An orientation certificate compares a full parent-relative orientation lock with the joint's allowed rotations, or two explicit orientations on the same anchor in a common frame. Both measurements include contact tolerance. A confirmed orientation conflict can occur with zero position locks.

For archived avoidance runs only. For a saved result, `first_unconfirmed_soft_refinement.diagnostic` can include the earliest remaining ordinary crossing. Inspect each window's optional `ordinary_avoidance_residuals` to locate the affected surface pairs. For example, to find the longest individual intersection segment and the side of playback on which it occurred, use the following code.

```python
for item in receipt.get("readback", []):
    for window in item.get("result", {}).get("motion", []):
        rows = window.get("ordinary_avoidance_residuals", [])
        crossings = [r for r in rows if "max_triangle_segment_cm" in r]
        if crossings:
            peak = max(crossings, key=lambda r: r["max_triangle_segment_cm"])
            print(peak["surface_a"], peak["surface_b"], peak["peak_s"],
                  peak["peak_side"], peak["max_triangle_segment_cm"])
```

Other rows can report `max_coplanar_area_cm2`, `max_negative_gap_cm` or `containment`. A crossing segment measures a line on one triangle pair. Check `first_observed_s`, `last_observed_s` and `observations` for the observed extent. The two times can include unobserved gaps. Inspect the pose on the requested mesh for the actual visual effect. A missing row alone cannot establish clearance between measurements.

A sliding joint can clear a crossing while a different pair still intersects. Compare the same two surfaces before and after the release, then read the joint on the neighboring native ticks. For a signed gap use the measured shortfall. For an open surface compare the observed contour with both patch sizes. A longer contour alone does not establish a deeper overlap.

### Checking multiple markers together

Request a group template on the binding. The rule selects up to two existing position, orientation or soft contact fields and reports `existing_members`. Replace any placeholder names, choose the interval where the selected channels overlap and edit the tolerances. Insert the named group at `rule["into"]` in the same draft.

```python
role_at = {**address, "key": ["bone_animation", binding]}
rule = payload(client.asset.find(at=role_at, want="rules", text="marker_groups",
                                 source="draft"))["rule"]
print(rule["into"], rule["entry"], rule["depth_order_example"])
```

For an existing multi-marker tool with two contact pads and two same-camera projection targets, a binding may include the following fields. Keep only the members present in your draft. Replace the example names with their exact source names.

```hjson
marker_groups: {
  grip: {
    range: [4, 12]
    targets: {tool: {position: 0.2, orientation: 2}}
    contacts: {pad_a: 0.1, pad_b: 0.1}
    depth_order: {front_first: {near: "front_view", far: "rear_view", gap_cm: 1, tolerance_cm: 0.1}}
  }
}
```

Use positive tolerances in cm for spatial and gap errors, degrees for orientation, unit-vector chord for direction and normalized screen distance for projection. Depth compares forward distances in cm. Use an `avoid` contact or an axis band for a later separation interval. A `release` event specifies velocity. The group shares the original solve and uses soft preferences.

```python
for item in payload(commit).get("readback", []):
    for motion in item["result"].get("motion", []):
        for name, group in motion.get("marker_groups", {}).items():
            print(name, group["satisfied_s"], group["longest_interruption_s"], group["missing_s"])
            for member in group["members"]:
                print(member["source"], member.get("max_error"), member.get("at_s"),
                      member.get("first_missing_reason"), member.get("missing_source"))
```

The report compares all members at the same native key, half interval or boundary. Duration counts adjacent spans whose measured endpoints agree. Missing observations break a run and leave its duration unconfirmed. Use the mesh measurements separately to check actual surface contact.

### Reading optional legacy self-collision in a draft capture

For formula motion use the saved sequence review above. From the finished `preview` above, read the observation for the frame you requested. A frame can have no collision row. The optional `adjacent_skin_fold_pair` is a representative surface pair and its compatibility name covers any bone pair.

```python
frames = preview.payload["latest_signal"]["payload"]["capture_receipt"]["frames"]
for frame in frames:
    for collision in frame.get("bone_collisions", []):
        pair = collision.get("adjacent_skin_fold_pair")
        if pair:
            print(frame["actual_display_frame"], pair["skeletal_mesh"], pair["lod"], pair["physics_asset"])
            print(pair["raw_length_cm"], pair["accepted_length_cm"], pair["effective_length_cm"])
            for field in ("witness", "retained_witness", "partial_witness"):
                if field in pair:
                    line = pair[field]
                    print(field, line["triangle_a"], line["triangle_b"], line["intervals"])
```

The pair lengths cover its measured lines. Each witness has its own lengths, posed endpoints in `world_cm`, and fractional intervals along one original line. At entry and during motion, the solver uses the actual binding's PhysicsAsset, including its override, with the bound skin and LOD. Only an interval with a certified reference-surface path within the two local shapes' smaller half-thickness is accepted. Unproven portions remain effective. In the F718 frame-0 LOD 0 draft, triangles 32422/33589 had a 0.616603 cm representative line accepted over `[0,1]`. The same surface group's total was 13.322104 cm. On a right-knee partial line, triangles 10344/11124 retained the portion from 0 to 0.0925293, including the sliver marked `unproven_at_geometric_precision`.

If `searched_beyond_accepted_crossing` is reported, inspect `outside_search_complete` and the optional `outside_feature_distance_cm` with `outside_triangle_0` and `outside_triangle_1`. The original intersection still has a zero `surface_pair_distance_lower_cm`. The outside feature can lie on this same triangle pair or another pair. Keep the raw crossing and the part remaining after local fold classification separate. Contact locks and joint limits retain their own readbacks.

## Editing an existing Control Rig track

For Control Rig motion, find the control with `asset.find(at=package, text=name, where={"kind":"rig_control"})` and open the returned `at`. Add the writable component name to that address's `key` and use `want="rules", source="ue"` to read input limits, eligible models and saved follow observations. A frame in `where` requests the evaluated native pose. A named contact additionally accepts `points.from.bone` and a bone-local offset to measure a physical point against the live marker. A follow's `collision_review` describes the last measured application and its coverage. The `issues` and warnings on the public result identify the affected location when constraints cannot be satisfied or verified.

In an existing draft, pass the absolute `animation.hjson` file path in `asset.apply([path], mode="check")` or `mode="commit"` to select that business file. An address inside `movie_scene.hjson` can refresh and reconcile other channels in the same file. A timed-out commit can still save the native asset. Establish its outcome through a saved readback before resubmitting.

## Existing workspace carrier and domain mechanics

Discover the current command with positive keywords through
`client.query.command_search(...)`, then read its exact usage with
`client.query.command_usage(...)`. Do not use a separate authoring-schema
command or a static template as the authoring contract.

The explicit workspace flow exports the target with
`workspace = client.content_graph.export_workspace(...)`. The exported HJSON is the source
of truth for editable fields and their type/value definitions. Edit the ordinary
HJSON files, then submit the directory through
`workspace.import_changes()`. Hidden workspace files retain
machine identity and concurrency information; callers do not edit them or
supply `expected_revision`.

For a workspace exported by `content_graph.export_workspace`, `workspace.import_changes()` uses `content_graph.import_workspace`. The authoring drafts above use `asset.apply`.
Exported directories support existing-asset edits. Inline and single-file
sources are reserved for missing targets. Missing-target initialization now
requires `structure`; the retired `fields` model is rejected before creation.
Initialization uses the common transaction through save, reload and final readback. The
verified inline case includes possessable bindings, root and bound float
tracks, sections and keys. If staging or final readback fails, creation
restores the original absence of the asset in memory, the registry and on disk.
The Sequence provider owns its domain mechanics,
while common source resolution, validation, transaction, persistence and
readback remain shared infrastructure.

## Missing-root Level Sequence

Submit the complete document through
`client.content_graph.import_inline(target, document)`. For destination
`/Game/Example/LS_New.LS_New`, the following authors an empty one-second
sequence at 30 display frames per second; these are chosen example values,
not a claim about UE factory defaults:

```hjson
schema: "uai.sequence.edit/1"
root: {
  type: "/Script/LevelSequence.LevelSequence"
  structure: {
    display_rate: { numerator: "30", denominator: "1" }
    tick_resolution: { numerator: "24000", denominator: "1" }
    playback_range: {
      clock_id: "level_sequence:/Game/Example/LS_New.LS_New"
      state: "authored"
      lower: {
        kind: "inclusive"
        point: {
          clock_id: "level_sequence:/Game/Example/LS_New.LS_New"
          tick: "0"
          rate: { numerator: "24000", denominator: "1" }
          state: "authored"
        }
      }
      upper: {
        kind: "exclusive"
        point: {
          clock_id: "level_sequence:/Game/Example/LS_New.LS_New"
          tick: "24000"
          rate: { numerator: "24000", denominator: "1" }
          state: "authored"
        }
      }
    }
    bindings: []
    root_tracks: []
  }
}
```

Every `clock_id` is `level_sequence:` followed by the destination's full
object path. Point rates must equal `tick_resolution`; the playback range
requires both bounds. Replace the example destination consistently.
Creation uses `structure`, not `create`, `fields` or a root `operation`.
Export the created asset to obtain its ordinary editable workspace.

## Existing assets

Existing Level Sequence root properties use the common category and type/value
format. For example, `AssetUserData` is an editable array and accepts a null
slot. Root-property import saves and reloads the asset before returning;
unedited MovieScene properties are preserved. An unchanged workspace is
rejected as having no explicit changes. This root-property path does not
establish support for arbitrary timeline structure edits. Existing non-float
tracks do not block root-property edits; an AudioTrack case has been verified.

Root settings also expose named `display_rate`, `tick_resolution` and
`playback_range` objects. Changing tick resolution invokes UE's native frame-time
migration after edits expressed in the exported clock/rate; the target sequence's
keys, sections and ranges preserve their time in seconds. Child sequences are
not recursively retimed. Native progress display may appear and closes when the
operation finishes. A 30-to-60 tick-resolution edit has passed save/reload and
independent export with existing key values and display rate preserved.
Ordinary directory editing supports existing String, Bool, Integer, Byte, Float, Double, Color,
FloatVector, DoubleVector and supported Transform scalar channels.
ObjectPath channels also support the reference contract described below.
`track_kind` reports the native class name and must remain unchanged; it is not a
creation selector. Eligibility uses the actual supported native channel proxy,
not a fixed track-class list. Unknown channels, channel overrides and unsupported
constraint contexts are rejected rather than omitted.
Root scalar tracks use a readable `root_tracks` map; each binding has a `tracks`
map. Existing tracks support `display_name` edits, deletion by removing an entry,
and clearing with an empty map. Readable aliases remain unique even when duplicate
display names collide with a literal numeric suffix. Captured track identity stays
hidden and is separate from its display name. Query
`client.timeline.track_candidates(target, query=...)` for readable native names.
Add a track map entry such as `MyTrack: { name: "<returned name>" }`, import without `sections`,
then read the refreshed workspace for its native section/channel template. Use `select`
only if import reports an ambiguous name. Candidate enumeration and import share
the same native class/context selection; the old Float/class initialization list
is not a creation catalog. Discovery reads native class/context eligibility without
executing section factories; section/channel templates come from the created track. For bound property tracks, provide
`object_ref` and `property_path` to the candidate query; native leaf-property
resolution supplies Vector dimensions, ObjectProperty class and Byte enum context.
Property-track matching follows the native exact track type and the property's
`SequencerTrackClass` override; shared C++ ancestry alone is not compatibility.
Float root-track creation has passed
save/reload and independent export with the original track and keys preserved.
Subsequent section/key creation from its exported native template has also passed
save/reload and independent export. Native MovieScene capture supplies complete
section-range and key-time defaults to the shared keyed resolver; composition does
not synthesize a second clock/default tree. Sparse new points may supply only ticks.
An omitted new section range uses the native section factory range, not the
sequence playback range. Set `range` explicitly for a desired finite or open span.
An explicitly empty range removes the section, matching native MovieScene reload.
WidgetBlueprint consumers use the same query with `animation_name` and the same
capture/resolver/update owner, as described in `t15_umg_widget_domain.md`.
LevelSequence `bindings` supports a new readable entry with
`binding_kind: possessable`, an `object_ref` public object path, and `tracks: {}`.
These entries can accompany the first save of a Level Sequence creation draft. A component binds relative to its owning actor. A fresh export of an older world-relative component binding can have an empty `object_ref`. Enter that same component's public object path and apply to restore playback while preserving the existing tracks.

To animate a prop's transform, call `client.timeline.track_candidates(sequence, binding_kind="possessable", object_ref=component_path, query="3DTransformTrack", property_path="Transform")`. Add a named track with the returned name and `property_path: Transform`, then author its `Location.X/Y/Z` channels. When converting a previous `RelativeLocation` vector section, keep its original keys and disable its section via `properties.Section.bIsActive.value = false` so only one track drives the prop. Preserve the component's rotation and scale when setting up the new native section.
Import and read the refreshed binding before adding tracks. Prepared and actual writes share
the new native binding identity internally; callers do not supply GUIDs.
A scene-object binding, bound Float property track, section and keys have passed
save/reload and independent export with pre-existing root tracks preserved.
For a generated actor binding, add an entry with `binding_kind: spawnable`, the
source Actor's public `object_ref`, and `tracks: {}`. The native binding factory
creates its resolver, Actor template and SpawnTrack. Import and read the refreshed
workspace to obtain the actual editable fields and native defaults. Export again
only if that directory was not refreshed; do not replace native defaults with guessed fields.
Binding `properties` exposes categorized reflected resolver records;
`template_properties` contains the corresponding template records, keyed by the
exported resolver name (for example `resolver_1`). Keep those keys and definitions
from the export. Edit the shared `type`/`value` fields instead of supplying native
binding GUIDs, locator storage or UObject paths for owned resolver instances.
When a new binding carries a record whose schema is already known, those properties
are applied after native creation through the same property editor as an existing
binding. They are not discarded or handled only for spawnable bindings.
The public `binding_kind` describes binding behavior; a custom resolver is stored
in a native binding reference and is not a mutually exclusive kind of possessable.
Custom binding deletion uses native player/spawn-register cleanup before unbinding.
Normal creation, resolver/template and SpawnTrack Bool edits, save/reload,
coexistence with ordinary bindings, live root-playback instance cleanup, and
repeated create/delete in one Editor have direct readback evidence. The common
prepared creation state also keeps generated object identities stable across
preview and commit. These cases do not claim every custom resolver or track plugin
has been exercised, or replace an artistic playback acceptance test.
Each track contains a readable `sections` map; each section contains its
categorized `properties`, using the common reflected `type`/`value` contract.
Track records likewise expose `properties`; recursive sparse edits preserve
omitted native fields. `object_property_definitions` links each track, section
and native section template to centralized definitions. `DisplayName` is excluded
from reflected properties: rename only through `display_name`. `SectionRange`
likewise stays under `range`, and native channels and type context have no second
reflected write path. Float verification covers evaluation options, track tint,
section active state, native new-section defaults, independent reload and late
failure recovery, preserving unrelated properties, channels and real bindings.
Existing track Group Conditions support sparse Operator edits and explicit null
clear, with readable enum definitions, nested condition preservation, independent
reload and late-failure recovery of the complete owned graph. Creating a condition
from a name on an empty single-owned field remains unsupported by the current
array-only candidate context; fixture initialization is not public creation evidence.
Nested owned `properties` use the same category/property-name `type`/`value` rows
as outer properties. Central definition references resolve within the ordinary
definitions file; hidden identity files are not needed to interpret these rows.
Fixed structs with no actionable
members, including the current easing/timecode shapes, are omitted through the
shared property projection; their native state is preserved. Empty growable
containers and selectable null owned references remain visible. This does not
establish editing native details controls outside the reflected field contract.
Each section also contains its
`range` and a `channels` map keyed by native readable names. Each channel contains
a `keys` map. Channels are fixed native members: adding or removing channel names
is rejected before writing. Edit or clear the keys inside the chosen channel.
The collection references `channel_definitions` and `key_definitions` indexed by readable track and channel
name, and `section_definitions` indexed by readable track name. Resolve the selected
key or section definition. The section template contains the
complete native channel set with empty keys, with identical templates deduplicated.
Add a map entry
using that template, remove an existing entry to delete it, or use an empty map
to clear the channel. Omitted record fields are preserved, including nested
`time` and `rate` members. Machine key identities and clock identity stay hidden.
Import preserves existing key values, interpolation, tangents and binding GUIDs;
the native channel orders keys by time. Value edits, moves across a neighboring
key, add/remove, and public clear followed by reload and new addition have been
verified through independent disk reload and fresh export. Section add/remove,
range updates, and clear followed by reload and new addition use the same
ordinary collection contract. Existing sections keep their full channel state,
and unrelated tracks and binding GUIDs are preserved. Omitted section fields
retain captured values; new sections use the exported template and inherited
clock defaults. Section, channel and key identities stay hidden, and separate per-section
or per-key files are no longer parallel write surfaces. Separate per-track structure
files have likewise exited in favor of the enclosing track collection. Ordinary
`section.keys` has exited; both single- and multi-channel sections use
`section.channels.<name>.keys`.
Section bounds support `open`, `inclusive` and `exclusive` independently on
each side. An open bound omits `point`; changing its kind to open removes the
captured point, while explicitly including a contradictory point is rejected.
Changing back to a bounded kind uses the exported template and inherited clock
defaults, so a sparse point can provide just its tick. Missing fields in an
unchanged branch retain their existing values. The shared section definition
lists the allowed kinds and required members.
Native-menu-created infinite Float sections support ordinary key editing and
range changes through save/reload, preserving the original bound objects in
the same world context. This does not establish saving or restarting that world.
Existing Float track rename/delete/clear has been verified through independent
reload, preserving survivor channels and unrelated bindings, including original
actor/component references in the same preview world. These checks do not establish
other channel types, binding structural edits, arbitrary
collection reordering, or saving/restarting the bound world.
New-track creation uses the separate candidate-based path described above.
If staging or final readback fails, saved root-property updates restore the
prior unsaved in-memory state and the original disk contents separately.
The same recovery has been verified for existing key-value, cross-order
key-time, key add/remove, section add/remove and open-range updates rejected after save and reload, including
owned track and section state. Track rename/deletion recovery also verifies the
desired saved and reloaded state before rejection, then separately restores the
complete dirty in-memory owned state and the different original disk contents.

Float and Double share numeric key capture and handle-preserving mutation.
Double values retain native double precision; capture does not narrow them to
float. The shared ScalarKey/ScalarSection definitions describe editable fields,
while new sections inherit their native type from the captured parent track.
Each numeric key exposes editable interpolation and tangent fields in `properties`,
using the common reflected struct codec and exported property/enum definitions.
`value_lexeme` remains the sole key-value field; `properties.fields.Value` is rejected.
Sparse property edits preserve omitted native fields, including nested tangent
members. New keys use native defaults and the selected channel's exported key
template. This follows native key-details assignment; it does not implicitly run
the separate whole-channel auto-tangent menu operation. Property edits, curve
evaluation changes, invalid-input rejection and post-save/reload recovery have
dedicated numeric-channel verification.

Each numeric channel also exposes `default` and `properties`. Set a default with
`{ is_set: true, value_lexeme: "6.25" }`; clear it with `{ is_set: false }`.
An omitted default preserves its current state. Clearing removes the prior value;
explicitly supplying a value with `is_set: false` is rejected. An unset default is
distinct from zero and does not restore the section's original default. Native
Float/Double precision is retained. Channel `properties` exposes only
`PreInfinityExtrap` and `PostInfinityExtrap` through shared enum definitions;
private key storage and a second default-value property are not editable.
The channel definition describes these branches and native defaults. A mixed
Transform case verifies default set/clear and no-key evaluation, extrapolation
outside both ends of the key range, independent reload and late failure recovery.
Other channels, keys and bindings remain intact; Float native checks also verify
that changing settings preserves the original key handle and complete value.

String channels use `value_type: string` and exact text in `value_lexeme`, including
empty strings, Unicode, quotes and newlines. They share the same key collection,
time, native templates and transaction path. A set empty-string default differs
from an unset default. String channels expose no invented tangent or extrapolation
properties. Mixed String/Float/Bool public editing, native section templates,
independent reload, complete non-target state and real bindings have been verified;
late recovery observes persisted edited text before rejection and restores the
original dirty memory and distinct disk state.

ObjectPath keys use `value_type: object_ref` (or `class_ref` for native class
properties) and `value: { path: "..." }`; `value: { path: null }` is a valid null
key. Resolve the centralized `value_definition` for the allowed class. Do not
also supply `value_lexeme`. Defaults use `{ is_set: true, value: { path: "..." } }`
or `{ is_set: false }`. Native null defaults mean unset, so `true` with a null
reference is rejected. New references use the shared property codec's resolution
and class checks; unchanged references, including existing dangling soft paths,
are preserved without capture loading them. New missing or wrong-class references
are rejected. Native section templates inherit the track's class context.
External asset-reference edits, null keys, time/collections/defaults, independent
reload and late recovery have been verified with complete non-target state and
real bindings preserved. Class-valued tracks also have public directory verification
using registered native classes: valid and wrong-class selection, class metadata,
null keys, defaults and section templates persist through independent reload.
Sequence-owned references and cross-world loading are outside this coverage.

Bool channels use the same key collection, time, default and transaction path.
Their keys use `value_type: boolean` and `value_lexeme: "true"` or `"false"`;
numeric coercion and invented key tangent properties are rejected. A set default
of false differs from an unset default. Resolve the exported `LevelSequenceScalar*`
definitions by their actual readable refs; each native channel supplies its own
key defaults. A mixed Bool/Float asset has verified key edits, movement, deletion,
clear/re-add, default set/clear, native section-template creation, evaluation,
independent reload and late recovery with unrelated state and real bindings intact.
Bool extrapolation follows native UE behavior: Linear returns the endpoint value,
and CycleWithOffset follows its cycle path rather than performing numeric offsets.
Integer channels share the same primitive path with `value_type: integer` and
strict signed int32 decimal lexemes for keys and defaults. Fractions, exponents,
booleans and overflow are rejected before writing. `bInterpolateLinearKeys` is
editable through channel properties; evaluation retains UE's native rounding and
extrapolation behavior. A mixed Integer/Float/Bool case verifies boundaries,
negative values, key collections, default set/clear, interpolation, native section
templates, independent reload and late recovery.

Byte channels without an Enum use integer key/default lexemes in `0..255`.
With an Enum, keys use `value_type: enum` and native enum names in `value_lexeme`;
defaults use the same names. Resolve `value_lexeme_definition` for the shared
enum type and candidates. Unknown names, numeric substitutes and out-of-range
bytes are rejected. Existing unnamed values export an empty name: leaving it
unchanged or omitted preserves the captured native value, while choosing a valid
name replaces it. New values cannot use that empty preservation form. If native
zero is unnamed, `value_lexeme_requires_selection` marks the key template as
requiring an explicit enum selection. New sections inherit the track's Enum;
editing does not replace its enum type. Named selection, unnamed old-value
preservation, byte bounds, defaults, native templates, independent reload and
late recovery have been verified. The enum fixture uses a registered native Enum;
Sequence-owned embedded enum objects are not covered.
Color and Vector tracks reuse the same Float/Double value, key, default and
transaction path. New Vector sections inherit the captured track's actual 2–4
channel dimension; missing or invalid dimension context is rejected before native
section creation. Color uses its native four-channel layout. Mixed Color,
two-channel FloatVector and three-channel DoubleVector edits and section templates
have verified complete unaffected channels, real bindings and independent reload;
Vector late recovery observes the edited clean reloaded state before rejection
and restores dirty memory and the distinct original disk state. This does not
establish arbitrary property-track support or validate every candidate-based
track creation context.
A mixed Float/Double asset has verified Double value/time changes, key deletion
and addition, clear/re-add, and new Double sections through active export/import
and independent reload. Existing interpolation, tangents, defaults, non-target
Float/Double state and real bindings in the same world remain intact. Double late
failure recovery observes the saved change before rejection and restores dirty
memory and original disk separately.

Transform sections use the same proxy enumeration and numeric mutation path for
nine named Double channels and the Float Weight channel. A mixed asset has
verified selected-channel value/time and key collection edits, clear/re-add,
creation directly from the exported section template, independent reload and late
failure recovery. The other channels, full tangents/defaults, TransformMask,
non-target objects and real bindings are preserved. Constraint channels, channel
overrides and other unsupported value types are not silently skipped. The older
Transform editing evidence does not establish new-track creation; the current
candidate-based creation scope is described above.

The thin CLI uses the same current command contract. Use command discovery and
usage for its invocation details; there is no Python-side Sequence/HJSON
business implementation.
