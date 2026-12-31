# T38 Modeling Geometry SDK and CLI

Import only `uai` and use `uai.connect_project()` for the local project. The final
manifest generates the active Modeling methods in their default namespaces:

```python
import uai

with uai.connect_project() as client:
    result = client.mesh.primitive_box_create(
        anchor="base_center",
        placement={
            "semantic_frame_id": "uai.world",
            "write_frame_id": "ue.world",
            "read_frame_id": "ue.world",
            "verify_frame_id": "ue.world",
            "unit": "centimeter",
            "translation": [125.0, -50.0, 30.0],
            "rotation_quaternion_xyzw": [0.0, 0.0, 0.0, 1.0],
            "scale": [1.0, 1.0, 1.0],
            "basis_evidence": "UE left-handed Z-up centimeters",
            "conversion_chain": "identity",
        },
        size_cm=[120.0, 80.0, 60.0],
        subdivisions=[2, 2, 1],
        target_ref="UAI/StrictV2/T38/Box_Default",
        color=[0.22, 0.36, 0.48],  # optional linear RGB; bundled metric grid
    )
```

New primitive outputs default to the plugin's metric grid material. Omit `color`
for its blue-gray base, or use three linear RGB channels in `[0,1]`. Optional
`material_ref` selects another material; do not combine another material with
`color`. Voxel-grid handles likewise accept `grid.apply(color=[0.55,0.25,0.07])`;
editing an existing grid otherwise retains its material and fixed ruler origin.
Colors are saved per component, without creating a material asset for each object.
The public Level HJSON component defaults also permit later color changes.
See the plugin's [material and persistence contract](https://github.com/xianruiyang/UeAgentInterface/blob/v2026.12.31/docs/active/t38_modeling_geometry_operation.md#bundled-metric-material).

The same namespace also exposes topology methods such as
`client.mesh.topology_mirror(...)`. The generic form uses the same generated
binding:

```python
result = client.mesh.modeling_session(
    action="observe_tool",
)
```

`mesh.topology.components.remove` and `mesh.topology.components.translate`
edit complete edge-connected triangle components of an existing target. Their
`bounds_min_cm` / `bounds_max_cm` are inclusive AABB limits in
`ue.mesh.target_local`, in centimeters; supply the existing `space_contract`.
Every vertex of a component must lie inside these limits. A partly enclosed
wall is excluded in full: these operations do not clip faces, weld coincident
positions, or expand a box to a component that merely intersects it.
`translate` also takes `translation_cm` in that same local frame and moves each
selected vertex once. Materials, UVs and unselected geometry retain their
existing data. An empty selection reports
`modeling_geometry_component_selection_empty` without changing the target.
The existing ModelingGeometry transaction, persistence and readback owner is
shared with the other topology operations. Confirm the intended components
from current geometry before applying bounds; an Actor's world Bounds alone
does not identify a component or its support surface.
Independent readback for these two operations compares the complete component
multiset against the pre-edit selection: removed components are absent,
translated components retain their shape at the requested offset, and the
others retain their position and shape. Component bounds use 0.01 cm tolerance;
the oriented-triangle/material shape digest uses 0.1 cm relative-position
precision. Boolean edits also use this component observation against the native
result computed from the actual target, operand, transform and options. They do
not assume that all boundaries close or that a union grows along a fixed axis.
The verification state includes expected/actual triangle, vertex, boundary-edge
and component counts. A top-level `ok` with a partial/mismatch outcome is not
semantic completion; inspect that outcome before applying dependent edits.

`mesh.modeling_session` owns Modeling Mode lifecycle, active-tool
observation, tool properties/actions, session-native actor selection, mesh
selection mode and screen selection, mesh save and explicit static asset creation. The supported actions are
`activate`, `observe_tool`, `start_tool`, `set_tool_property`,
`invoke_tool_action`, `accept_tool`, `cancel_tool`, `set_actor_selection`,
`set_selection_mode`, `clear_mesh_selection`, `select_via_screen`,
`save_mesh_asset`, `create_static_mesh_asset`, `create_solid`, `read_solid`, `edit_solid` and `bake_solid`. Read selection through `world.selection`; call
`mesh.element.select_by_ray` and `world.object_snap_to_surface` directly for ray
selection and surface snapping. Actor-mesh replacement is HJSON desired state;
its old typed command is dormant. Historical `modeling_*` registered command
names are not callable aliases.

For `set_tool_property`, `input.tool_properties` contains one direct descriptor:
`{property_set, property_path, kind, value}`. Copy its selector, type and value
shape from the current `observe_tool` response; do not send a property-set
object containing a nested `properties` array. `start_tool` may include a batch
of these descriptors; `set_tool_property` edits one descriptor in the current tool.
`target`, when needed, is an exact identity string. Property failures preserve
the common authoring diagnostic, including the property path and available
expected/actual values or source location. Other session failures expose the
native cause and action as `error.diagnostic.code` and `error.diagnostic.stage`,
with the actionable native/input reason in `error.diagnostic.message`. Explicit
internal context remains in the machine receipt.

`mesh.primitive.*.create` produces a world `DynamicMeshActor`;
`target_ref` identifies that Modeling result, not a `/Game/...` Static Mesh
asset to query through the asset registry. If a native Modeling tool is used
to produce an asset, read its actual output type and asset-generation settings
before accepting it. The generic `accept_tool` receipt does not promise a
`created_asset_path`; read the resulting selection and `save_mesh_asset` receipt
for the actual native output. Creation wrappers that return `created_asset_path`
provide that same asset identity directly.
`save_mesh_asset` only saves Static Mesh packages already referenced by the
selected actors (or `input.actor_ids`). It does not convert Dynamic Mesh actors
or choose an output asset path; its receipt lists `saved_package_paths`.

To keep the source Actor and save a standalone StaticMesh at a specific unused
project path, pass the exact DynamicMeshComponent or single-DynamicMesh Actor:

```python
result = client.mesh.modeling_session(
    "create_static_mesh_asset", target=source_component_path,
    input={"destination_ref": "/Game/Blockout/SM_Stair"},
)
result.raise_for_error()
mesh_path = result.payload["observation"]["created_asset_path"]
```

The asset contains LOD0 geometry in the component's local coordinates. Apply
the original component world transform when placing it. The action saves only
the named asset and leaves the original placement, selection and world intact.
It transfers persistent material slots, simple collision shapes, the complex
collision setting and default collision responses. Construction logic and other
Actor behavior stay on the source. An occupied destination returns
`modeling_asset_destination_exists`.

### Editable solids and closed profiles

Call `client.mesh.modeling_session("create_solid", target="WestArch", input={"recipe": recipe, "color": [0.55, 0.25, 0.07]})`.
The optional `placement` object maps the result from its local space to the editor world using
`translation_cm`, `rotation_quaternion_xyzw` (unit quaternion), and `scale`. It defaults to identity.
Loft and boolean recipes use the bundled metric material by default. Optional `color` sets its
three linear RGB channels in `[0,1]`. Combine a custom `material_ref` with its own material parameters
and omit `color`. Invalid RGB returns `modeling_color_invalid`. Combining `color` with a custom
material returns `modeling_color_requires_metric_material`. Both fail before an actor is created.
The tint and ruler origin are component defaults. The initial mesh bounds set the origin, or the
actor's local origin does if a colored boolean result starts empty. Editing or baking the solid
preserves these defaults. The response's `observation.actor_ref` identifies the
one resulting DynamicMeshActor. Use that unchanged with `read_solid`, `edit_solid` and `bake_solid`.
Use the ordinary editor save for that level or external actor package. Reopening the saved level restores
the recipe, named segments/steps, privately captured operands and the last built mesh.

A loft defines named profiles in local XY centimeters. Each segment starts at the previous endpoint.

```python
recipe = {
    "kind": "loft", "base": "outline", "height_cm": 40, "tolerance_cm": 0.25,
    "profiles": {"outline": {
        "start": [-50, 0], "segments": [
            {"id": "sill", "kind": "line", "to": [50, 0]},
            {"id": "jamb", "kind": "line", "to": [50, 100]},
            {"id": "arch", "kind": "arc", "via": [0, 150], "to": [-50, 100]},
            {"id": "return", "kind": "close"}
        ]}}
}
```

A cubic segment uses `{"id":"curve","kind":"bezier","c1":[x,y],"c2":[x,y],"to":[x,y]}`.
Each profile optionally has a rigid `pose` with local `translation_cm` and `rotation_quaternion_xyzw`.
Give `height_cm` to extrude a copy. Alternatively use `end: {"kind":"profile","profile":"top"}` to
loft to another posed profile, `{"kind":"point","point_cm":[x,y,z]}` for an apex, or
`{"kind":"ridge","points_cm":[[x1,y1,z1],[x2,y2,z2]]}` for a ridge. Point and ridge coordinates are
in result-local space. For named end profiles, optional `end.anchors` pairs segment **starts**,
e.g. `[{"base_segment":"sill","end_segment":"front"}]`. In the returned observation,
`construction.profiles[profile_id]` reports the sampled closure, point count, profile-local
minimum and maximum, `size_cm` and `area_cm2`. Curve tolerance controls these sampled dimensions.

A boolean recipe has one explicit `base` and an ordered `steps` array. Each step has a unique `id`,
an `operation` of `union`, `difference` or `intersection`, an `operand` and an optional `enabled` flag.

```python
recipe = {
    "kind": "boolean", "collision": "walkable",
    "base": {"kind":"box", "size_cm":[400,40,300]},
    "steps": [{"id":"opening","operation":"difference",
               "operand":{"kind":"box","size_cm":[200,40,200],"pose":{"translation_cm":[0,0,-50]}}}]
}
result = client.mesh.modeling_session("create_solid", target="Gatehouse", input={"recipe":recipe})
result.raise_for_error()
actor = result.payload["observation"]["actor_ref"]
edit = client.mesh.modeling_session("edit_solid", target=actor, input={"changes":[
    {"op":"set","path":"/steps/opening/operand/size_cm","value":[120,40,200]}]})
edit.raise_for_error()
```

The native operands can be centered `box` solids, `hemisphere` solids
(`radius_cm`, optional `longitude_segments` and `latitude_segments`), lofts, or closed
mesh snapshots (`{"kind":"mesh","source_ref":exact_path}`). For a mesh snapshot, give a StaticMesh
asset, a current-world DynamicMesh or StaticMesh component, or its single-mesh actor.
An explicit operand `pose` maps source-local geometry to result-local geometry. A placed
source without a pose freezes its scene transform relative to the initial result; a bare asset
uses identity. An existing source actor keeps its scene role. Private operands and intermediate
steps have no scene placement, collision or surface-overlap participation of their own.
Difference always subtracts the step operand from the running result. Touching faces are evaluated
by native volume boolean semantics, independently of the separate same-facing scene overlap query.
An empty result has zero geometry and collision.

`read_solid` reports the authoritative recipe, its numeric `recipe_revision`, every operand and ordered intermediate
geometry summaries, along with the actual result geometry and component collision. `edit_solid` accepts
optional `expected_revision` and a `changes` array. Paths use named object fields and stable
step/segment IDs, e.g. `/profiles/outline/segments/arch/via`. Use `set` with a new value,
`remove`, `append` on an array, or `order` with the complete ordered array of IDs.
`set /steps/opening/enabled false` disables a cut. An empty changes array rebuilds the recipe.
Each rebuild starts from the stored base. Failed steps report their ID and leave the previous recipe,
mesh and collision intact.

Set `recipe.collision` to `preview` (the default, collision disabled), `walkable` for exact
stationary triangle collision, `convex` for a convex stationary solid, or `movable` for simple
collision generated with UE's convex decomposition. Inspect the returned shapes and verify the intended
crossing or standing surface with a world trace. `bake_solid` explicitly removes the recipe
and its private operands from the specified actor in place. Its existing final mesh, pose, material
and collision stay on the actor. The separate `create_static_mesh_asset` action saves a standalone
StaticMesh while retaining the source actor and any editable recipe.

The public SDK also accepts the same UE world placement as editable solids.
Pass `placement={"translation_cm": [125, -50, 30]}`, with optional
`rotation_quaternion_xyzw` and `scale`. Rotation and scale default to identity.
Other frames and the exact CLI use the full form below. The verified primitive
result provides `result.payload["actor_ref"]` for subsequent operations. The
request's `target_ref` is a label and may differ from the created object name.

```python
result = client.execute(
    "mesh.primitive.box.create",
    {
        "anchor": "base_center",
        "placement": {
            "semantic_frame_id": "uai.world",
            "write_frame_id": "ue.world",
            "read_frame_id": "ue.world",
            "verify_frame_id": "ue.world",
            "unit": "centimeter",
            "translation": [125.0, -50.0, 30.0],
            "rotation_quaternion_xyzw": [0.0, 0.0, 0.0, 1.0],
            "scale": [1.0, 1.0, 1.0],
            "basis_evidence": "UE left-handed Z-up centimeters",
            "conversion_chain": "identity",
        },
        "size_cm": [120.0, 80.0, 60.0],
        "subdivisions": [2, 2, 1],
        "target_ref": "UAI/StrictV2/T38/Box_Default",
    },
)
```

The CLI forwards one identical request:

```text
ueagentinterfacecmd exec mesh.primitive.box.create --params-json '{"anchor":"base_center","placement":{"semantic_frame_id":"uai.world","write_frame_id":"ue.world","read_frame_id":"ue.world","verify_frame_id":"ue.world","unit":"centimeter","translation":[125,-50,30],"rotation_quaternion_xyzw":[0,0,0,1],"scale":[1,1,1],"basis_evidence":"UE left-handed Z-up centimeters","conversion_chain":"identity"},"size_cm":[120,80,60],"subdivisions":[2,2,1],"target_ref":"UAI/StrictV2/T38/Box_Default"}'
```

For unknown command names or parameter shapes, follow [public command discovery](../PYTHON_SDK_AND_CLI.md#command-discovery).
Search matches only positive tokens from registered command names, registered keywords and
registered synonyms; execute the selected generated SDK method unchanged.

Existing-carrier methods take `target_ref`; binary operations additionally take
`operand_ref` and its transform. Carrier revisions are resolved and frozen by
the server owner, so the generated SDK neither accepts nor returns them.

The client contains no HTTP implementation, retry, alias, registry fallback,
parameter remapping, geometry processing, persistence, rollback or Unreal
Engine business behavior. Inspect `Result.ok` and the operation's terminal
projection; `state_unknown` is never safe for automatic replay.
