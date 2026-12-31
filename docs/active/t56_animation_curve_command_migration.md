# Animation curve and sequence commands through the default SDK

For Blend Space choose the 1D or 2D folder factory and supply `create.inputs.skeleton`. Edit its axes and samples in the draft and commit with `asset.apply`. Native sampling still uses `animation.blend_space.sample`.

For unknown command names or parameter shapes, follow [public command discovery](../PYTHON_SDK_AND_CLI.md#command-discovery).
The normal SDK methods are:

```python
client.animation.blend_space_sample(...)
client.animation.sequence_pose_sample(...)
client.animation.sequence_root_motion_analyze(...)
```

The exact CLI uses ueagentinterfacecmd with the current command name and one JSON
parameter object. Inspect a nested query parameter from the generated contract:

```powershell
ueagentinterfacecmd describe animation.sequence.pose.sample --parameter input --pointer /properties/time_point
ueagentinterfacecmd describe animation.sequence.root_motion.analyze --parameter input
```

These local descriptions expose the actual required fields, types, constants,
enums and interval bounds. No task-specific generated projection remains active.

BlendSpace definitions, AnimSequence bone tracks/curves/events/metadata, Montage
structure and PoseAsset source pose data use ordinary HJSON workspace export/import.
Missing Montage targets and PoseAssets sourced from an existing AnimSequence can
be created with `import_inline`; the root fields are documented in T23.
Their former typed mutations and
asset `read` commands are dormant compatibility identities, not default named
SDK methods. Pose sampling, root-motion and BlendSpace sampling remain separate active
queries; workspace export does not replace evaluation.

Content targets accept current names returned by `query.content.search` through
the shared content resolver, as well as exact object paths. Explicit runtime
subject and rig bindings retain priority; they are not reinterpreted as assets.

For BlendSpace sampling, each `blend_parameters` item binds by `axis_ref`, not
array order. Use `x`/`y`/`z`, the native `axis_index` as a string (`0`/`1`/`2`),
or a unique native axis display name from the exported definition. Coordinate
and index identifiers take precedence over display names. Omitted coordinates
are zero; unknown, ambiguous or duplicate axes return an explicit diagnostic.

AnimSequence pose/root-motion query points use the exact native clock
`animation_sequence:<full UObject path>` and the asset's native frame rate.
Root-motion analysis requires explicit lower and upper points; open bounds are
not an implicit full-animation range. Obtain duration/frame rate from the current
asset document and specify the intended interval. Semantic time errors identify
the required clock/rate/bounds rather than reporting a missing readback.

`client.animation.sequence_pose_sample(target=sequence, input={"time_point": point, "skeletal_mesh": mesh, "bone_refs": ["foot_r"]})`
reads the saved sequence's compressed pose on the selected mesh. The observed
state reports `sample_mode=compressed`, the resolved `skeletal_mesh`, and
`pose_space=bone_local`. Request each ancestor needed to reconstruct a heel's
component transform. Omit `skeletal_mesh` for the original raw bone-track query.

HJSON writes use the common durable operation lifecycle. Skeleton, bone, curve,
event, metadata, Montage and BlendSpace fields come from the exported domain
document; query parameters come from the generated signature and on-demand parameter schema. Pose, bone-track, root-motion, and
blend-space spatial values explicitly carry semantic_frame_id, unit,
basis_evidence, and conversion_chain; the SDK does not infer them.

Write success requires terminal projection and independent persisted readback
after reload. Invalid skeleton, track, curve, key, event, montage section,
sample, timebase/frame, spatial frame, or stale revision fails before mutation.
Unknown state requires reconciliation. Cleanup removes only owned fixtures and
verifies absence independently.

## Inspecting an animated surface crossing

Use `animation.sequence.surface_intersections` with an explicit AnimSequence, SkeletalMesh and render LOD. Equal frame bounds select one pose. This example reads the F718 frame-0 shoulder crossing using the public SDK.

```python
result = client.animation.sequence_surface_intersections(
    sequence="/Game/UAI/Animation/DanceReferenceRebuild/AS_MannyF718PoseReview",
    skeletal_mesh="/Game/Characters/Mannequins/Meshes/SKM_Manny_Simple",
    lod=0, start_frame=0, end_frame=0, step_frames=1, event_limit=32,
)
result.raise_for_error()
folds = result.payload["adjacent_skin_folds"]
print(result.payload["skeletal_mesh"], result.payload["lod"], folds["physics_asset"])
for pair in folds["bone_pairs"]:
    for field in ("accepted_witness", "retained_witness"):
        line = pair.get(field)
        if line and {line["triangle_a"], line["triangle_b"]} == {33589, 32422}:
            print(line["raw_length_cm"], line["accepted_length_cm"], line["effective_length_cm"])
            print(line["intervals"])
```

To author a local clearance after reviewing a crossing, inspect `event["peak_witness"].get("material_hint")`. Use `from_bone` and `target_bone` as the two bone frames on the same binding with the sampled LOD. Copy `from_cm` and `target_cm` into a patch pair. Check the optional target-local `direction` against the intended side. An `avoid` pair can use a finite `support_cm` around this point. Inspect the mesh scale before using `face_radius_cm` since long thin faces can extend into unrelated regions. Do not apply this value as a gap. Retest the actual contact interval and neighbouring frames. [Patch contacts](t22_sequence_domain.md)

For timing use `coverage.timing_seconds.total` and `geometry_wall` alongside
`coverage.geometry_lanes`. Per-stage work from different samples can overlap.
The query settles only the selected sequence's existing compression task.
`compression_ready_at_load` and `compression_ready_at_scan` report validity
before and after this step. They cannot establish which pose source every UE
playback override will use.

`adjacent_skin_folds` keeps its compatibility name across all bone pairs, including nonadjacent bones and seams with no shared weights. The independent query reads the selected mesh's effective PhysicsAsset. Ordinary bone authoring uses the bound component's effective PhysicsAsset, including overrides. Use the same mesh, LOD, reference scale and asset when comparing the two queries. [Reading a draft capture](t22_sequence_domain.md#reading-optional-legacy-self-collision-in-a-draft-capture)

The F718 query with `PA_Mannequin` returned about 0.6166 cm raw, 0.6166 cm accepted and 0 cm effective on triangles 33589/32422. Its `verified_reference_path` spans fractions 0 to 1. The two half-thicknesses are 8.535752 and 6 cm, and `surface_path_upper_cm` is about 3.413 cm. The same three length fields at the top of `adjacent_skin_folds` cover the sampled selection. A `bone_pairs` row covers one pair of regions, and its witnesses each describe one original line.

For a partial line, read each `classification` with its `from_fraction` and `to_fraction`. `verified_reference_path` contributes to the accepted length. `reference_distance_exceeds_scale` records a proven over-scale interval. `no_certified_reference_path`, `missing_reliable_local_shape` and `unproven_at_geometric_precision` keep the affected intervals in the effective length. The `crossings` and `local_crossing_review` sections use that remainder.
