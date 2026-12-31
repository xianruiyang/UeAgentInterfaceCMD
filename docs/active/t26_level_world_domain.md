# T26 Level/World SDK Projection

When the command is unknown, use positive-keyword `client.query.command_search(...)`,
then `client.query.command_usage([...])` for the selected exact command IDs.
Use the public asset draft for full or scene-focused editing. The scene profile
exposes Intensity and LightColor on light components, and AttenuationRadius on
local lights. Other light-specific settings require a full draft.

```python
opened = client.asset.open(at=target, profile_id="scene_editing")
opened.raise_for_error()
# Read level.hjson and edit the relevant Actor file in the opened draft.
client.asset.apply([opened], mode="check").raise_for_error()
# With the target map current, inspect the proposed placement when needed.
context = client.world.scene_context(input={"workspace_root": opened.payload["draft"], "surface_overlap": "exists"})
context.raise_for_error()
overlap = context.payload["analysis"]["surface_overlap"]
client.asset.apply([opened]).raise_for_error()
```

For a blank map or a switch to a saved map, issue the finite `world_context`
session and open the target with the same client. The SDK waits at the first
dependent call and returns the original transition error if it failed. A
standalone `exec editor.session` finishes these two policies before exit.
Use the returned handle explicitly for a standalone SDK transition. Persistent
sessions such as partition loading still retain their handles.

The SDK returns the completed scene query in `world.scene_context`. Use
`client.execute_exact("world.scene_context", params)` for explicit observation
or cancellation of a deferred query.

Omit `profile_id` for the full draft. Both directories can coexist. Reopen using `client.asset.open(at=draft)` to retain the chosen projection. Actor or Component fields outside the scene profile keep their native values. Handwritten out-of-profile changes receive a diagnostic. Keep the complete PostProcessVolume Settings value when editing a member of that struct. See the [native field scope](https://github.com/xianruiyang/UeAgentInterface/blob/v2026.12.31/docs/active/t26_level_world_domain.md#optional-scene-editing-profile). Geometry analysis reports its actual examined scope and is optional for committing a draft.

For a proposed placement in the current editor map, pass the selected draft directory as `input.workspace_root` to either scene query. An explicit region limits the analysis. An `exists` result can stop at the first observed overlap. If the draft or its relevant native inputs change, query it again for current evidence.

The older directory-workspace examples in this reference use a compatibility handle named `workspace`. Its `scene_context()` and `geometry_overlap()` can share prepared analysis and its paged results. Its explicit `import_changes(analysis=overlap)` validates the analyzed version against the changed input, relevant objects, assets and neighborhood. The asset draft takes the directory returned by `asset.open` and commits through `asset.apply`.

For the current loaded scene, the two exact command IDs are `world.scene_context`
and `world.geometry_overlap`. Supply `input.targets` with exact Actor/component
references, or `input.regions` with `min_cm`/`max_cm` triples. `margin_cm` adds
context around each region; `near_distance_cm` controls the reported near-surface
distance, not a universal safe spacing. The default is 0.01 cm. For example:

```python
result = client.execute("world.geometry_overlap", {"input": {
    "regions": [{"min_cm": [0, 0, 0], "max_cm": [400, 400, 300]}],
    "limit": 40,
}})
if result.operation is not None:
    result = result.operation.finish_result()
result.raise_for_error()
analysis = result.payload["analysis"]
```

For loaded spline meshes, `bounds_cm` follows the component's deformed world bounds.
The component matrix alone does not encode deformation. Geometry queries use
`spline_mesh_source_lod0`: the mesh build scale followed by the component's spline
slices, then the placement transform. These are source triangles, not material
or Nanite output. A changed spline or a different mesh can invalidate the slice
domain. Inspect coverage for proposed changes that need a live rebuild.

To list objects intersecting a modeled solid in the **current loaded world**, pass the
exact Actor or component reference (for a particular ISM/HISM placement use the
returned `object_ref` ending in `#instance:N`).

```python
result = client.world.scene_context(input={"volume_ref": solid_actor_ref, "limit": 40})
result.raise_for_error()
analysis = result.payload["analysis"]
```

The reference must resolve to one closed, nondegenerate StaticMesh LOD0 or current
DynamicMesh. An editable boolean supplies its evaluated mesh, including its holes.
The selected placement is excluded. The query first narrows by bounds, then
examines mesh surface contact (including touching), component containment in
either direction, and the actual root position of actors without mesh components.
The latter have `representation: actor_location`. Source LOD0, dynamic triangles
and local Landscape heightfield cells are geometric representations; a deformed
or unavailable mesh is listed in `volume.unresolved_objects` when its geometry
cannot be established. The rows in `objects` identify component/instance and
`actor_ref`; deduplicate by `actor_ref` for an actor list. Each row has a
`volume_match`. Check `status` and `volume.coverage_complete` before interpreting
an empty page. An open, ambiguous or unverifiable source cannot certify a volume.

`analysis_ref`, `offset`, `limit` and optional exact `object_ref` page the same
snapshot, including unresolved rows. A changed placement, relevant source revision
or changed dynamic mesh invalidates it. Optional `triangle_budget` limits pair
and containment probes. This live query is an alternative to `regions` or
`targets`; Level workspace analysis continues to use its draft scope.

To look for surfaces that overlap **inside** those boxes, add `"region_mode": "exists"`. Use `"fragments"` for grouped results, `include_contours=True` for sampled world polygons, or `highlight_seconds=3` for temporary Editor outlines. The detector compares distinct loaded StaticMesh/ISM/HISM placements, DynamicMesh components and Landscape tiles. A single placement's internal triangles are outside this check. DynamicMesh neighbors contribute current source triangles in their actual world transform. The report gives per-box areas, confirmed fragments, near candidates and budget status. Read `region_source_count`, `region_geometry_snapshot_count`, `region_source_status` and the paged `coverage` rows for each component’s class, identity and state. A stopped or partially covered search can report `undetermined`. Final rendered depth behavior depends on the view, materials and LOD.

Both the region query and the optional draft surface report require same-facing world surfaces for confirmed and near results. Opposite sides contribute no area, even for a two-sided material. Component and instance transforms affect winding; a mirrored Nanite-capable instance with unresolved raster-path facing is listed as incomplete coverage.

For a Level edit, the four public operations are `content_graph.export_workspace`, `world.scene_context`, `world.geometry_overlap` and `content_graph.import_workspace`. To include a detailed surface report in the second operation:

```python
context = workspace.scene_context(surface_overlap="fragments", include_contours=True)
analysis = context.result.payload["analysis"]["surface_overlap"]
```

The result has `state="proposed"`. The context still returns its normal object and neighborhood rows. `surface_overlap="exists"` stops after the first confirmed overlap; `"fragments"` reports grouped samples. Passing `regions` clips the report to those boxes. Omitting `surface_overlap` keeps context lightweight. The report shares the draft preparation with the context. Its limits and incomplete coverage are reported separately. An explicit `context.geometry_overlap()` retains its existing independent geometry analysis, and `workspace.geometry_overlap(region_mode="fragments")` can inspect the draft directly. `workspace.import_changes()` applies the edit. Pass `analysis=context` only to bind the import to that snapshot.

For an explicitly requested check of current editor MainPass geometry, add
`"geometry_scope": "main_pass_eligible"` inside `input`. The default `all` keeps
general geometry and full metadata binding unchanged. The opt-in scope filters
registered primitives with native `IsVisible()`, an owner not hidden in the editor,
and `bRenderInMainPass` before triangle capture; it does
not imply viewport visibility or final render geometry. It cannot be combined
with `workspace_root` or changed while reusing an `analysis_ref`.
Unsupported eligible primitives remain capture-time coverage omissions, so moving
particle bounds do not stale the known geometry subset. Consumed geometry,
qualification and related qualified membership changes still invalidate it.
`geometry_candidate_count`, `scope_filtered_count`, `scope_uncovered_count` and
paged `coverage` make the restricted coverage explicit. A context projection of
that ref returns geometry consumers, not complete neighbor metadata. Targets add
their bounds to the neighborhood; combining regions and targets is not an
intersection filter. Use ordinary `scene_context` for a complete metadata query.

`payload.analysis` contains counts, timings, paged `objects` or `facts`, and
explicit coverage/limitations. Reuse the returned `analysis_ref` in either command
for another projection/page; `object_ref` filters one exact object. Each of objects,
facts, surface totals and coverage has its own count and `has_more` indication.
Names are navigation data, not a statement of narrative purpose. Geometry facts
are not pass/fail design judgments or proof of visible Z-fighting. See
[the native contract](https://github.com/xianruiyang/UeAgentInterface/blob/v2026.12.31/docs/active/t26_level_world_domain.md#scene-context-and-geometry-analysis)
for representations, ratios, unsupported cases and resource bounds.

Completed geometry snapshots retain their materialized facts, totals, coverage
and binding metadata for paging; they do not pin consumed raw mesh/BVH buffers.
The shared mesh-version cache remains reclaimable. Genuine live geometry budget
failures remain explicit incomplete coverage.

A successful bound import also returns `payload.scene_analysis`. It distinguishes
the saved mutation from the post-apply comparison. `geometry_recheck_required`
means that native results differed or could not be predicted; use the handle's
context projection to page `recheck_objects`, then analyze those actual objects and
their neighborhood. The old handle becomes a historical analyzed snapshot, not a
fresh scene read. Recover a transport-interrupted import through the existing
operation/recovery path; do not replay the mutation to obtain diagnostics.

Editable native `AWorldSettings` properties are exported into the same Level
workspace's World target `properties.hjson`, grouped by native categories. Edit its current typed property values and
call the same `workspace.import_changes()`. GameMode Override uses the exported
native `DefaultGameMode` property; use its declared class-reference shape. The
common reflection and durable-readback owners apply these settings without
changing omitted properties or using dormant typed World commands.

The same World properties contain `General.level_world.value`. For legacy
streaming, edit `streaming_levels`, keyed by existing map package paths. Rows
declare `streaming_class`, `editor_visible`, `transform`, and (for Dynamic
subclasses) `initially_loaded`/`initially_visible`. Set a row to `null` to unlink
the map without deleting its asset; omissions preserve baseline state. Actor
hierarchy items expose `level`: changing it moves the Actor to the persistent map
or a loaded associated sub-map, preserving world placement. Consume refreshed
identities after a native move. Hidden loaded sub-map Actors/Components are editable.
The shared transaction saves source and target maps and verifies reloaded state.

For spatial streaming, place native Level Streaming Volume Actors in the
persistent map using the normal `world.actor_candidates` placement workflow.
Use the returned candidate so Unreal's box-volume factory builds the brush.
Position and scale the volumes with their Actor transforms. Once placed, copy
their actual Actor paths into the desired sub-map's `streaming_volumes` list:

```hjson
streaming_levels: {
  "/Game/Maps/L_East": {
    streaming_class: /Script/Engine.LevelStreamingDynamic
    initially_loaded: false
    initially_visible: false
    streaming_volumes: [
      "/Game/Maps/L_Main.L_Main:PersistentLevel.LevelStreamingVolume_0"
    ]
  }
}
```

Omit `streaming_volumes` to retain the current bindings. An explicit empty list
unbinds every volume from this sub-map. A volume may control several sub-maps.
Use its existing reflected Actor properties to set `StreamingUsage`,
`bDisabled` and `bEditorPreVisOnly`. Choose Dynamic for a sub-map that should
unload in play; an Always Loaded class retains its own residency policy.

In the Editor, associated legacy sub-maps remain loaded; `editor_visible` is not
a runtime streaming request. `world.streaming_levels` separately reports actual
`loaded`/`visible`, `editor_visible`, requested `should_be_loaded`/`should_be_visible`,
and Dynamic `initially_loaded`/`initially_visible`. Runtime behavior requires its
own validation. The Level transform uses centimeters and pitch/yaw/roll degrees.

`world.streaming_levels(input={"level_packages":["/Game/Maps/L_East"]})` also
returns the native class and each bound volume's `actor_path`, `usage`,
`disabled` and `editor_preview_only`. Optionally include `volume_points_cm`,
e.g. `[{"components":[500,0,75]},{"components":[1200,0,75]}]`, in the input.
Each volume's `contains_points` returns native brush containment in input order
in world centimeters. A null entry means brush distance could not be evaluated.
The point test measures shape. Runtime streaming further considers local player
viewpoints, usage, preview and disable settings, and unload timing.
For actual game-state readback, use `context={"state_plane":"runtime_instance",
"world_identity":"<live game World object path>"}`. With only an Editor World
available this query reports `streaming_runtime_world_unavailable`.

For an ordinary saved map, use the native `partition-convert` WorldBuild policy
described in [T59](t59_world_command_migration.md). It creates a separate `_WP` map;
`create_world_partition` on blank-map creation is a different workflow.
On an existing World Partition map, use
`General.level_world.value.world_partition.streaming_enabled`. Default HLOD Layer
and other reflected WP settings use the existing `WorldPartitionSetup.WorldPartition`
owned-object properties; Actor spatial loading, RuntimeGrid and HLOD Layer use
their exported native property units. Export includes unloaded WP Actors through
scoped native descriptor loading. HLOD Layer asset editing and native generation
are separate operations; see [T59](t59_world_command_migration.md). Enable Streaming
only toggles streaming on an existing partition; it does not convert map formats.
Generated HLOD component `bVisible` is controlled by UE's Editor HLOD subsystem
and is not exported as a persistent edit; normal component visibility is unchanged.
Use `world.partition(input={"include_actor_descriptors": True})` for descriptor-only
inspection of unloaded Actors, external packages, membership and loading status.

Create a DataLayerAsset through `uai.world_data_layer.edit/1` (root type
`/Script/Engine.DataLayerAsset`, asset kind `data_layer`), or edit its exported
Reflection workspace. In the map's `General.level_world.value.data_layers`, add
an entry keyed by the exact existing asset object path, for example:

```hjson
"/Game/Maps/DL_Stage.DL_Stage": {
  initially_visible: true
  initial_runtime_state: "Activated"
}
```

`initial_runtime_state` accepts `Unloaded`, `Loaded`, or `Activated` on Runtime
layers only. The native instance is created when missing. Omitted rows/fields
preserve existing state; null deletion, hierarchy and private/external Data Layers
are not supported. Actor membership uses the exported `DataLayers.DataLayerAssets`
array of asset references, with the normal Level save/reload transaction. Initial
runtime state is configuration; temporary Editor loading/visibility uses the
`data-layer-editor-state` session in T59 and is restored on close.

For staged read-only inspection, the `structure` section of `content_graph.compound` returns the `actors`
container and each Actor's `actors/<actor-key>/components` container.
The `items` section of `content_graph.compound` uses the same Actor keys as the exported HJSON and the
native Component names within their Actor container. Pass the returned
container and item names directly to subsequent queries; duplicate Component
names across Actors require the container scope. Actor items also provide
`object_ref` for commands that accept a native object reference. Attached Actors
also return `attachment.parent_object_ref`, including when only the child is
selected. The default compact CLI view uses these paths for generated Actor
identities. Request `fields: ["name", "managed_id"]` when editing an attachment.
The `properties` section of `content_graph.compound` selects these names through `owners` and `containers`.
Results are in `payload.entries`; do not use the internal adapter's
`owner_ids`/`field_ids` names or expect `payload.items`. Query values locate current
state; the workspace's typed property documents are the editing contract.
These queries consume the same Level authoring capture as workspace export,
including its authorability rules and reflected property descriptors.
The `parent` relation identifies a Component's owning Actor; scene attachment
and relative transform remain in the Component item's `attachment` state.

Level Actor items also expose read-only `geometry_components` for attached
InstancedStaticMesh and SplineMesh components, including generated transient
components that are intentionally absent from editable workspace items. ISM
`instances` contain world translation, rotation (pitch/yaw/roll in degrees),
scale and instance index. SplineMesh `start/end` and tangents use world space
and centimeters; `world_transform` records the component transform.
`offsets` are separately tagged `spline_cross_section` and are not included
in the reported centerline endpoints. These observations are not authoring
properties and must not be copied into Level workspace structures.

For edited actors owning active editor PCG components, persistent Level import
settles the native input refresh before saving. PCG-managed meshes and its
non-user-managed World service Actor are excluded from editable source; inspect
the generated result through `geometry_components`. The Level draft flow closes
its own transaction before waiting for PCG. This has worked with synchronous
loading and with the default spawner settings on a built-in engine mesh.
Graphs waiting for another editor callback may still time out. On timeout
inspect the reported refresh, generation, cleanup and transaction state, then
check the map and dirty resources before deciding whether a retry is needed.

Creating an Actor by volume class initializes a missing brush with the editor's
native box-volume builder before the authored transform is finalized. This includes
`NavMeshBoundsVolume`. Existing shapes, clones and placement-factory geometry
are preserved. Resizing an old volume with no brush cannot create geometry.
Recreate that empty volume or restore its brush before building navigation.

After all Actor/Component input updates, Level imports publish the final bounds of
new or resized NavMeshBoundsVolume actors, process the world's pending native
navigation updates, and finish submitted generation work on registered navigation
data before capturing the save inventory. Automatically created navigation actors
and their completed updates are saved together, so reload does not recreate their
identity or require regeneration of an intermediate navigation state. Unchanged
bounds are not resubmitted for unrelated edits. The import retains the configured
navigation update policy and does not force a full navigation rebuild. This boundary
applies to directory and inline imports, including caller-controlled map saves.
The navigation `world_build` result reports native build completion. It does
not certify walkable coverage. A zero-radius volume warning in Map Check or
an unmoving agent in PIE still requires inspection of bounds and walkable surfaces.

Use `client.content_graph.diagnostics(...)` for explicit read-only diagnostics;
`ueagentinterfacecmd` exposes the same command-search, command-usage and execution surface.
T13 remains the shared recursive initialization owner: do not use or invent `level_apply_folder`
or another Level-specific HJSON ingress.

## Actor creation and component scope

For a draft addition, query the target level's `actors` collection by class.
Use a file listed in its `actor_files`, including on a blank map.

```python
at = {"root": opened, "file": actor_file, "key": ["actors"]}
page = client.asset.find(at=at, want="addable", text=class_name, template=True).raise_for_error().payload
[item] = page["items"]  # unique match with an entry
shard = client.draft(opened, item)
shard.value.update(item["entry"])
shard.save()
```

The entry contains the native or generated class path. For multiple matches,
select by the returned full class name. Query the native placement menu only
when its display names or factories matter. Call `client.world.actor_candidates(target=target, query=...)`
with a saved map package (`/Game/Maps/L`) or its matching object path
(`/Game/Maps/L.L`). Both resolve to the same World scope. `category` is optional
placement context. Blueprint SCS queries use `asset.find` at the Blueprint component parent.
For a placed Level Actor use `client.world.component_candidates(target=actor_object_ref, ...)`,
where the exact `object_ref` comes from the `items` section of `content_graph.compound`. Its Actor-owned
`components` collection supports instance additions/removals through the same
workspace import. For independent scene parts, place separate Actors; component
support does not require or justify a whole-scene Blueprint/container.

In both full and `scene_editing` drafts the instance key and owning shard
supply the default label and level. Specify placement fields as needed.
Save the shard, apply the draft and use the current index
again after reopening.

In the separate `actor_component_hierarchy` semantic export the minimum edit is a
keyed Actor item with a direct `name` or `id` field:

```hjson
actors: {
  NativeCube: {
    name: Cube
  }
}
```

The map key is the Actor instance identity. Do not write a nested
`candidate: {name, select?}` object in this semantic workspace. The common keyed-item
projection constructs that internal candidate only after parsing the visible
HJSON. When a non-default placement category is required, copy the category to
the item's declared `placement_context.category` field.

Discovery returns base names. If an import reports a real same-name ambiguity, copy
the returned `select` beside `name` and retry. Actor alternatives may use an asset
`folder`, `class_module` or `factory_module`; these are short semantic namespace values,
not machine paths. `select.folder` identifies the candidate asset's directory, separately
from the placed Actor's folder. Do not invent selector values.

`world.actor.candidates` reads the native placement menu. A names-only result is not an initial
property descriptor. Add known placement fields (`label`, `folder_path`, `level`,
`transform`) using their current exported shape, in the same first import when
already known; an extra empty-Actor import is not required just to set placement.
For a mesh candidate, native placement supplies its mesh component. Reflected
component fields come from the refreshed workspace after creation; do not put
`StaticMesh`, `OverrideMaterials`, or arbitrary initial `properties` on an Actor
creation row. Use the generated `examples/index.hjson` for the current collection,
not a legacy actor-array schema or an entire search result.

## Creating and removing Level instance components

Query a small candidate/property scope before constructing a new component:

```python
result = client.world.component_candidates(
    target=actor_object_ref,
    describe={"name": "Point Light", "fields": ["Intensity", "AttenuationRadius"]},
)
result.raise_for_error()
description = result.payload["description"]
```

Use a returned candidate name; do not guess localized names or `select` values.
The result gives native defaults, creation support, and `unavailable_fields` when
requested properties are not editable. Copy only the needed returned property
descriptors and change their values. In the exported Actor-owned `level_components`
structure, retain existing rows and add:

```hjson
components: {
  // Keep the captured rows here.
  GuideLight: {
    name: Point Light
    // properties: [selected description.properties with edited values]
  }
}
```

The new map key is a valid UE object name. `name` selects the component type;
`select` resolves actual name ambiguity. `properties` is the common descriptor
array returned by `describe`, not an arbitrary map of property names. Omission
uses native defaults. An optional `attachment` follows the current Level-exported
shape; do not substitute Blueprint `parent` syntax. Import creates, initializes,
saves and refreshes through the existing public workspace path.

Remove an instance-added component by deleting its exact captured map key and
importing the same workspace. Keep unrelated keys. Native/class/SCS components
cannot be removed this way because their owner reconstructs them; edit that source
instead. Removing component files/directories is not deletion. Do not simultaneously
remove a component and edit its state/properties, or remove an Actor while editing
its components. Existing components' `class` is captured type context; their
ordinary `properties.hjson` remains the property-editing owner.

The collection belongs to an already captured Actor. When creating an Actor,
consume the import refresh before adding components. This does not change Actor
candidate defaults or add `describe` support to `world.actor.candidates`.

## Component properties and same-Actor replacement

Resolve the Actor key, component container, and native component name from
`content_graph.compound (structure/items)`. For example, after those names are known:

```python
result = client.content_graph.compound(
    target=target,
    input={"section": "properties", "options": {
        "containers": ["actors/<actor-key>/components"],
        "owners": ["<component-name>"],
        "fields": ["StaticMesh", "OverrideMaterials", "BodyInstance"],
    }},
)
result.raise_for_error()
entries = result.payload["sections"].get("properties", [])
```

Replace the placeholders with returned names. Many Actors have a component named
`StaticMeshComponent0`; its Actor container is required to disambiguate it. Use
only fields applicable to that component type.

For a Level draft, open the package as in the first example, locate the component
with `asset.find` and submit the saved draft with `asset.apply`.

The following layout applies to an **existing full workspace**. Use its SDK
handle for export and import.

```python
workspace = client.content_graph.export_workspace(
    target, name="scene-edit", profile_id="llm_authoring"
)
workspace.result.raise_for_error()
print(workspace.path)
```

Locate the component's ordinary `properties.hjson` under the returned workspace.
The query Actor key may be its label while the directory uses its native object
name; do not construct a file path from the label. In that file, change the
existing `categories.StaticMesh.StaticMesh.value` and/or
`categories.Rendering.OverrideMaterials.value` when those categories are exported.
An `object_ref` value is the replacement asset's exact object-path string;
`object_ref[]` is an array of such values. Preserve the file's actual category,
`type`, and `definition` rather than copying a definition number from an example.
Leave the Actor's hierarchy row, class and component identity intact. Incoming
Actor and component references then continue to target the same objects in the
ordinary StaticMeshActor case. Renaming a newly created Actor to the old label is
not an identity-preserving replacement.

This changes the placed component's references, not the shared assets. Reconcile
material slot indices, mesh-local pivot/bounds and any required collision changes
with the selected mesh; changing `StaticMesh` alone does not establish placement
or collision correctness. Material overrides are indexed by the new mesh's slots;
map the intended materials to those slots and clear obsolete overrides using the
exported array shape (`null` for a slot that should use the mesh material, or an
empty array when no instance overrides are wanted). Do not retain surplus old
overrides merely because the import accepts them. For a construction-script-owned
component value, edit the actual Blueprint owner when an instance override would
be overwritten; reconstruction can also change component identity.

For a mesh/material-only edit, `scene_editing` can reduce export cost. Use a full
workspace if this replacement also edits collision or referring properties. Reuse
successful refresh rather than capturing the map again after each small change.

## Stage management with existing HJSON

Use the existing Level workspace for all three stages. At creation, assign Actor
`folder_path` such as `SceneContent/LevelBlockout/Region/Part`,
`SceneContent/ArtBlockout/Region/Part` and `SceneContent/FinalScene/Region/Part`.
Use one scene-content root with stage folders immediately beneath it; nesting
inside a stage is flexible. Every scene-content Actor, including lights and
gameplay, must be below a stage folder. Retain the project's established names
when they express this structure; do not put a separate `Shared`/`Environment`
group beside the stages. Shared gameplay can be grouped inside its owning stage.
For an existing Actor carried into the next stage, retain its identity/references
and update `folder_path` to that receiving stage before retiring the old content;
record the old folder if the transfer must be reversible. This concerns placed
instances, not duplicating source assets in the Content Browser. A folder is
organization, not an enable/disable switch. Stage state is not a new HJSON schema
or command.

For a reversible transition, keep the old Actor/component rows. Select the actual
replaced instances, including their old dedicated collision and auxiliary
presentation, while preserving other regions and shared gameplay. Capture their
public identities and original values in the existing layout/replacement record.
Keep the complete `actors` map for later edits. Omitting an Actor from an `asset.apply` draft leaves its UE instance in place, but the omitted row can remain absent from that local draft.

Export with `profile_id="llm_authoring"` using the workspace call above. The
optional `scene_editing` profile supports display edits, but excludes the collision
fields required for static retirement. Locate the applicable native properties
in the captured Actor/component documents; edit their `value` while preserving
the actual `type`, `definition` and unrelated fields:

| Property | Retained static blockout's off-stage value |
| --- | --- |
| Actor `bHidden` | `true` (game-hidden) |
| Component `bVisible` / `bHiddenInGame` | `false` / `true` |
| Primitive `CastShadow` / `bGenerateOverlapEvents` | `false` / `false` |
| StaticMeshComponent `bUseDefaultCollision` | `false` |
| `BodyInstance.value.fields.CollisionProfileName` | Native `NoCollision` profile where supported by the project |
| `BodyInstance.value.fields.CollisionEnabled` | `NoCollision` |

These are field edits inside the existing exported wrappers, not a replacement
component document. `bHidden` alone does not hide an Actor in the Editor;
component visibility is needed for persistent display isolation. Apply the
relevant settings to each component that contributes to the old presentation.
If only comparing visuals temporarily, do not describe remaining collision or
behavior as inactive.

For StaticMeshComponent, **do not omit `bUseDefaultCollision=false`** when the
instance must stop colliding. UE otherwise takes collision from the mesh asset:
an import can return success with a readback warning and the object still blocks.
Set that flag and the `BodyInstance` settings in the same import. Do not modify the
shared mesh asset or rely on HJSON field order. Preserve the original complete
collision configuration for restoration; switching profile can also normalize
`ObjectType` and `CollisionResponses`.

Import once for the known batch. Consume warnings and `workspace_refresh`, not
only top-level `ok`. A relevant `readback_mismatch` means the intended state was
not established; inspect the actual refreshed values before a dependent action.
For collision retirement, a bounded `world.capsule_path` or other applicable
static query through the old collider distinguishes a real state change from
visibility-only success. It does not verify runtime gameplay. A valid refreshed
workspace is reusable; do not repeatedly export the entire map after each edit.

To restore, use that current workspace (or export again if stale), resolve the
same instances, and restore the recorded original values including collision
inheritance and normalized collision fields. Merge only the affected fields;
keep later unrelated Actor additions, transform/material changes and other stage
content. If another edit changed one of those fields, reconcile that change rather
than blindly overwriting it. Keep current type definitions; they can be regenerated
after normalization. Do not copy an old whole workspace or assume every original
flag was true. Retire the corresponding replacement presentation when returning
to the old one; keep stage ownership so it remains recoverable.

For behavior-bearing content, use its existing Blueprint/component lifecycle and
report what was actually stopped. Hiding, NoCollision and disabled Tick do not
prove timers, AI, interactions, audio or effects stopped; `bAutoActivate=false`
only configures initialization. Old light contributions, navigation and baked
data are separate from this mesh recipe. Retaining instances also does not unload
their assets or exclude them from cooking. Existing sublevel/Data Layer workflows
remain available for suitable maps; temporary Editor state and runtime state
must not be conflated. No PIE is required to edit these configurations.

Bounded verification (UE 5.6, 2026-10-29): three independent static-mesh Actors
were placed in distinct stage folders on a temporary ordinary Level. Retiring
only the level-blockout Actor produced no readback warnings with the complete
recipe; a Pawn-channel capsule path changed from blocked to clear and remained
clear after saving and reopening the map. Restoring original values returned
the blocker with the same component identity; all 25 public workspace documents
returned to their baseline, with the other two Actors unchanged. The fixture was
deleted and GreyCanal restored without edits. This covers static instance
configuration, persistence, scoped preservation and that collision query; it does
not certify rendered pixels, Blueprint/runtime deactivation, baked lighting,
navigation rebuilds, loading performance or cook exclusion. No PIE was started.

## Composing new parts and retiring old Actors

For permanent removal with `asset.apply`, add the new candidate rows and set the exact
retired entries to `{"$delete": true}` in their original `actors` maps. Preserve the other
rows. The server interprets the marker as a deletion request. Omitting a key from the
draft alone sends no such request. Do not hand-write `operation`, internal GUIDs, or hidden manifest entries.
Removing a Component file/directory is not a public Component deletion method.
For retained, recoverable old-stage instances, keep those rows and use the stage
retirement procedure above instead of deletion.

Before editing, identify what is replaced and which relationships need to survive:
old Actor/component -> replacement part(s), retained gameplay owner, known referring
field -> responsible new target, and old-content disposition. Keep this in the
existing layout/replacement record when recovery or multiple steps require it;
do not add a parallel replacement registry. One old visual object can become
several independently placed parts, while a scalar reference still needs one
semantically appropriate target. A reference to an interaction owner may belong
on the retained gameplay Actor rather than on any new decorative mesh.

If the new Actors need only known placement fields and no unresolved target
references, additions and removals can share one import. Otherwise:

1. Add the new Actor rows with known placement and stage ownership, preserving
   old and unrelated rows. Import and consume the same workspace refresh.
2. Obtain actual new Actor/component identities and exported property documents.
   Configure those parts and explicitly update the needed supported references.
3. Retire old presentation: remove the precise old keys for permanent replacement,
   or apply the preceding stage-retirement recipe for reversible retention.
   Configuration, reflected reference changes and removal can share this import
   once the new targets exist. Do not also edit the deleted Actor's properties.

Keep the intermediate overlap out of completion screenshots. Independent old
collision, lights and other presentation follow their actual ownership, not only
the old mesh's name. Keep genuinely shared gameplay active. An unsuccessful or
uncertain import is not an instruction to replay the whole replacement.

New Actors do not inherit old identities or incoming references. A folder-scope purge is useful
only when that complete folder scope is intended; it is not required for an exact
keyed Actor replacement. Same-workspace transaction behavior and remaining
boundaries are defined in [Plugin T26](https://github.com/xianruiyang/UeAgentInterface/blob/v2026.12.31/docs/active/t26_level_world_domain.md#replacement-through-the-existing-workspace).

Use `workspace.import_changes()` for that same directory. Target identity, revision,
apply evidence and independent readback remain service-owned; the caller consumes
the public result and refreshed HJSON. If import reports
`content_graph_import_applied_workspace_refresh_failed`, the asset was applied:
recover the workspace by exporting, rather than replaying the import. Common HJSON source resolution, hidden revision
custody, transaction, persistence and readback remain shared; Level mechanics
own only World/Actor/Component behavior.

### Finding and rebinding the relevant references

For the selected map, use a current full `llm_authoring` workspace. Search its
ordinary `targets/` content for the exact old Actor/component paths and inspect
the referring property or relationship, including nested values. Keep dependency
summaries and generated definitions out of the edits. This is scoped discovery,
not proof that all consumers across the project have been found. The scene profile
omits most reference-bearing properties. Other maps, Level Script/Blueprint nodes,
Sequence bindings, soft references and name-based lookup logic may need their own
existing domain entry according to the known consumer; do not blindly replace
the old string across files.

`asset.relations` reads on-disk package dependencies. The Level `relations` section of
`content_graph.compound` reads membership and component ownership. For an incoming
Actor reference, inspect the reflected field on the known consumer.

For an ordinary reflected Actor reference, obtain the new value through the
existing query. For example, after creating a part named `NewPrimary`:

```python
items = client.content_graph.compound(
    target=target,
    input={"section": "items", "options": {"containers": ["actors"], "items": ["NewPrimary"],
           "fields": ["name", "object_ref"]}},
)
items.raise_for_error()
new_actor_ref = items.payload["sections"]["items"][0]["object_ref"]

reference = client.content_graph.compound(
    target=target,
    input={"section": "properties", "options": {"containers": ["actors/RefOwner/components"],
           "owners": ["MyConstraintComp"], "fields": ["ConstraintActor1"]}},
)
reference.raise_for_error()
```

`RefOwner`/`MyConstraintComp` are example names from a Physics Constraint fixture,
not a required scene pattern. In that existing component's exported document,
replace only `ConstraintActor1.value` with the returned `new_actor_ref` string,
keeping its `object_ref` type/definition. Query values can display `{path: ...}`;
the HJSON authored value uses the exported string form. For a component reference,
obtain the actual component's `object_ref` and respect the property's required
class; an Actor path cannot substitute for a component path. Existing workspace
aliases stay bound to retained units when membership changes; a separate fresh
workspace can choose different aliases for the same native object.

For Actor attachment in an asset draft, locate the parent in the Level and write its returned `{file,key}` position to the child's `state.attachment.parent.at`. Apply the draft and read back the resulting relation in the Actor file.

Explicitly rebind known relationships before or in the supported same-world
removal import; otherwise native deletion may leave null/unresolved consumers.
Separate asset imports are not one transaction. If a consumer has no supported
rebind path, retain its still-needed logical owner and retire only the old
presentation where valid, or report that specific migration unfinished. Do not
clear the reference or duplicate behavior merely to make removal succeed.
Actor attachment is a separate relation: its current `parent_managed_id` field
does not accept an Actor key or `object_ref`; preserve existing valid exported
values and do not invent identifiers for a new parent. See Plugin T26 for this
boundary. Reversible visual restoration also needs the original reference values
if this transition transferred them; restoring visibility alone does not undo a
reference change.

Consume the refreshed component values, surviving native identities and old-content
disposition. Verify only the relationships and spatial/runtime behavior relevant
to this replacement; configuration success does not certify appearance, traversal,
animation or gameplay. Bounded ordinary-Level verification (UE 5.6, 2026-10-29)
covered Cube -> Sphere plus a material override on the same Actor/component,
preserving a Physics Constraint's Actor reference and other exported object state.
It also covered creating two parts, then in one import configuring the primary
part, transferring `ConstraintActor1` to it and deleting the old Actor. Saving and
reopening preserved both new Actors, the transferred reference and material; the
unrelated Actor's native identity and properties were unchanged. Imports had no
readback warnings. The fixture was deleted and GreyCanal restored unchanged.
This did not exercise new Actor attachments, component-reference transfers,
Blueprint reconstruction, cross-map/Sequence bindings, runtime behavior or visual
quality. No PIE was started. Reversible static retirement retains the preceding
stage-management section's separately verified scope.

Spline Component `SplineCurves` uses the shared property codec, in Blueprint
component templates and Level component instances alike:

```hjson
SplineCurves: {
  type: spline
  value: {
    schema: "uai.spline.points/1"
    points: [
      { input_key: 0, type: "Linear", position: [0,0,0], rotation: [0,0,0,1], scale: [1,1,1] }
      { input_key: 1, type: "Linear", position: [1200,0,0], rotation: [0,0,0,1], scale: [1,1,1] }
    ]
  }
}
```

Positions and tangents are in the Spline Component's local space, in centimeters;
rotation is a quaternion in x/y/z/w order. Point keys must increase. Point types
are `Linear`, `Constant`, `Curve`, `CurveClamped`, and
`CurveCustomTangent`; custom tangent points also provide `arrive_tangent`
and `leave_tangent` three-number arrays. Edit the exported category/property,
not a new Level-specific structure. The shared apply owner synchronizes native
spline state, preserves edited points against construction-script defaults and
rebuilds derived curves. Reparameterization tables and automatic tangents are
not authoring fields. Closed-loop settings remain their separate native properties.
