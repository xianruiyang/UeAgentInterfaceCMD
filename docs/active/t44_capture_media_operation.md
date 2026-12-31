# T44 Capture/media operation authority

The general capture entries are `capture.image.execute`,
`capture.media.execute`, and `capture.render.execute`. The folder-learning entry
`asset.folder.preview` shares their image Operation and artifact owner. They are discovered with
`client.query.command_search(...)` and `client.query.command_usage([...])` using
exact command IDs; the same public command contract is used
by `client.capture.image_execute(...)`, `client.capture.media_execute(...)`,
`client.capture.render_execute(...)`, and `ueagentinterfacecmd exec`. Historical screenshot
IDs are non-executable mechanics identities, not aliases or alternate routes.

The three general capture requests use the same envelope:

- `subject_ref` is the exact viewport, asset, actor, media source, or render
  resource identity.
- `policy_id` chooses one catalogued behavior. For `capture.image.execute` only,
  omission selects the default observation below. An explicit value always wins;
  null, empty, whitespace and unknown values remain errors. Media/render operations
  still require an explicit policy.
- `parameters` carries the selected policy's documented fields.
  `output_file`, when supported, is the requested final
  artifact path; native capture first writes to operation-owned staging and the
  artifact publisher refuses to overwrite a file not owned by the same owner.

Image defaults are resolved once by the Capture Media policy owner, without
loading an asset or opening an editor to guess intent:

| Subject with omitted `policy_id` | Selected policy and boundary |
| --- | --- |
| `capture-subject:viewport:active` | `policy:image-capture:viewport/v1`; current Level camera/display state, with the existing capture/warmup restoration contract |
| `capture-subject:asset:<object-path>` | `policy:image-capture:asset-preview/v1`; the asset preview owner resolves the actual class/target and its applied `preview/` configuration |
| Actor, folder or other subject | `capture_image_default_policy_unavailable`; choose an explicit policy for framing, candidate comparisons or the other observation |

An asset reference is not a promise of a renderable preview. Unsupported classes
or targets retain the native preview diagnostic; no SceneCapture or graph fallback
is attempted. In particular a UWorld/map asset is not an instruction to open or
switch Levels: use `viewport:active` for the currently open Level. Blueprint
component preview requires the native components-capable editor; graph/window
capture requires its explicit policy. A Level Sequence asset preview uses its
native preview configuration; independent sequence-camera/time rendering still
requires `level-sequence/v1` explicitly. Parameters incompatible with the selected
default fail as `capture_image_default_parameters_invalid` before opening a
preview, rather than guessing a different observation. When both optional
arguments are omitted, the named SDK method supplies `parameters={}`.
The request on the wire always includes an object. Raw CLI calls and explicit
policies still require `parameters`. Native policy selection and validation are unchanged.

The terminal `capture_receipt.policy_id` is always the actual selected policy;
`policy_defaulted` distinguishes omission from explicit selection. Policy variants
describe explicit requests and retain their constant `policy_id` requirement.

For `capture.image.execute`, use
`ueagentinterfacecmd describe capture.image.execute --parameter policy_id`
to inspect the current public policy enum. The public `parameters` descriptor is an
object without a nested schema (`schema_available: false`); the internal
`x-uai-policy-contracts` metadata is not exposed by that CLI/SDK descriptor.
Use the policy contract below and, for native asset preview, the exported `preview/`
fields. See [local MP4 and comparison](#local-mp4-and-comparison) for recording examples and [lifecycle and evidence](#lifecycle-and-evidence) for handling the result.

## Asset folder contact sheets

`asset.folder.preview(folder, options?)` creates readable PNG sheets containing
asset names and native thumbnails. `folder` is a UE content folder such as
`/Game/RuinedCrypt`. `options` supports:

- `recursive` (default `true`).
- `class_paths`: exact class paths such as `/Script/Engine.StaticMesh`; derived classes are included.
- `page_size` (default `24`, positive integer): assets returned by this call. Larger pages split into sheets of at most 24 tiles; there is no fixed upper page limit.
- `generate_missing` (default `true`): load and render only current-page assets without a valid cached thumbnail. Set `false` for cache-only inspection.
- `after`: the preceding result's `asset_catalog.next_after`, with the same folder and filters.

The registry results are sorted by exact object path. The receipt's `asset_catalog`
contains `total_assets`, `page_start`, `returned_assets`, `available_thumbnails`, `cached_thumbnails`, `generated_thumbnails`,
`has_more`, optional `next_after`, and `items`. Each item retains `name`,
`object_path`, `class_path`, `thumbnail_status` (`cached`, `generated`, `missing`, `invalid`, `load_failed`, `unsupported`, or `render_failed`),
and zero-based `sheet_index`/`tile_index`. `sheets` records image dimensions and item
ranges. Sheet 0 declares `uses_primary_artifact=true`; other sheets declare `raw_artifact_index` into the ordered `additional_artifact_refs`, matching the existing capture sheet contract. SDK consumers use `receipt.primary_artifact` and `receipt.additional_artifacts`; `receipt.artifacts` traversal order is not page order. An empty page produces an explanatory sheet rather than inventing an asset.
Pagination is over the current registry; imports/deletions between calls can change
the total. Exact `object_path` values remain usable in subsequent asset calls.

The native mechanics first read memory, package and external thumbnail caches without loading asset UObjects. With `generate_missing=true`, only missing current-page assets are loaded one at a time and passed to UE's native thumbnail renderer, without opening asset editors. Generated previews are reused in the native in-memory thumbnail cache; this command does not save or dirty packages. It does not flush all asset compilation or texture streaming; assets without a usable renderer retain an explicit status and identity. A thumbnail is not proof of current scene lighting or unsaved asset appearance. Names use native font rendering on an offscreen target; the world and the user's windows are untouched.

The dedicated command maps to the single image policy
`policy:image-capture:asset-folder-thumbnail/v1`, with subject
`capture-subject:asset-folder:<folder>`. It uses the ordinary finite Operation and
verified image artifact publisher. Finish it, inspect the native receipt, then
materialize the images. `asset_catalog.timings` reports registry, thumbnail and
sheet production seconds, with `generation_seconds` as a subset of thumbnail time; transport and Operation polling are outside those phases.

Level viewport policies (`viewport`, `pcg-viewport`, `viewport-buffer`,
`viewport-sequence`, and `transform-candidates`) draw and read the selected
viewport's existing render target without restoring, showing, activating or
resizing its native window. `viewport/v1` also supports an Editor launched
minimized before its viewport has a drawable extent. It initializes that same
selected Editor `FSceneViewport`; it does not substitute a SceneCapture or a
different camera.

For `viewport/v1`, optional `render_width` and `render_height` request an exact
temporary native render extent, even when the pane already has a positive size.
Supply both as integers from 1 to 4096, for example
`parameters={"render_width":1920,"render_height":1080}`. This renders the same
Editor viewport at that extent without resizing or activating its host window;
it does not enlarge a previously read smaller screenshot. The native renderer
may still upscale from its own internal view resolution. The projection uses the requested
aspect ratio with the existing camera/FOV. AA, screen percentage and temporal
history remain native renderer policy, not a guarantee of internal 100% resolution
or fully converged history. Do not combine this pair with `cold_start_render_size`.

Optional `cold_start_render_size: {"width":1280,"height":720}`
specifies render pixels, with integer dimensions from 1 to 4096. At zero native
extent, omission uses the viewport window's single-monitor work area; unavailable
window/display information falls back to the primary monitor, then 1280×720.
Automatic sizing preserves that aspect ratio and caps the longest edge at 4096.
It never uses the combined virtual-desktop width. An existing positive native extent always takes
precedence, so this parameter is not a general viewport resize command. Only a
zero/nonpositive native extent uses the requested/default size and its aspect
ratio. This size is an explicit offscreen capture policy, not a measurement or
restoration of the user's window. `max_size` remains an output downscale limit;
`viewport.state.restore` does not restore window or render-target dimensions.

Initialization temporarily fixes the existing viewport's render extent and
releases that fixed-size constraint on success and failure. The initialized RHI
resource remains usable while minimized; subsequent normal Slate layout can
resize it to the displayed viewport. No window geometry or persisted layout is
written. The native allocation can issue an initial draw. Cold initialization and explicit-size capture
then schedules two initialization draws in distinct Editor engine frames and
continues capture on a later frame, so the renderer can process the first native view
before readback. It shares the sequence capture's ticker/cancel/cleanup owner;
it neither recursively ticks the world nor produces an intermediate image.
An initialized viewport without an explicit size and with `temporal_check="off"` retains immediate capture. Requested single-image
warmup draws remain additional draws, not a promise of full world simulation or
convergence of every temporal rendering effect.

`capture.viewport_initialization` reports `performed`, `extent_source`
(`existing_viewport`, `cold_start_request`, `zero_extent_window_display_work_area`,
`zero_extent_primary_display_work_area`, or `zero_extent_fallback_1280x720`),
`explicit_render_size` is the source for the exact size pair; `reason` distinguishes
`zero_native_extent` from `explicit_render_size`,
`native_width_before`/`native_height_before`, `render_width`/`render_height`, and
`fixed_size_before`/`fixed_size_restored`, `native_width_after_restore`/
`native_height_after_restore`, `restore_skipped_external_size_change`,
`host_window_before`/`host_window_after_restore`, `engine_frames_observed` and
`initialization_draws`. Native capture dimensions and final
artifact dimensions remain separate. An unavailable viewport, invalid request,
or failed native initialization returns a diagnostic without activating the
window. The other policies listed above retain their existing preparation
contracts; these single-image sizing parameters are specific to `viewport/v1`.
The scope restores both the prior RHI extent and its automatic/fixed-size policy;
an intervening external size/policy change is left intact and reported instead.
Host-window observations are Slate screen coordinates/units plus foreground,
visible and minimized observations, not an OS layout snapshot or focus command.
Warmup keeps the requested number of draws. Pixel readback synchronizes the
queued rendering; capture does not present the window or flush after each draw.
Configured/effective realtime state is restored after the temporary capture
override. Explicit editor opening/focus and asset-editor policies with their own
documented window-mutation permissions remain separate operations.

### Frame-bound shadow evidence and an explicit OnePass contrast

`viewport/v1` accepts `shadow_onepass: "preserve" | "off"`; omission preserves
the renderer. `off` is a temporary diagnostic of the single existing
`r.Shadow.Virtual.OnePassProjection` control, not arbitrary console execution.
For example use `parameters={"shadow_onepass":"off","format":"png"}`.
It affects this renderer global during the operation, not only one pixel/view;
it never persists config or changes AA, exposure, lights or scene content.

The additional details JSON records `primary_view.shadow_runtime` and, when
sampled, `frames[].shadow_runtime`. Values are the integer render-thread shadow
copies of VSM Enable, SMRT AdaptiveRayCount/RayCountLocal/SamplesPerRayLocal,
OnePassProjection and MaxLightsPerPixel at the bound primary View hook. Frame
IDs and monotonic RT time identify the observation. Missing values are null.
`flags_at_game_thread_preparation_only` and its timestamp describe an earlier
GT flag/priority snapshot, not RT flags per sample. `render_view_bound` validates
the target View association; `readback_bound` additionally requires the internal
rect used for flicker comparison. With temporal off, the observer arms after
legacy warmup and does not install the AfterDOF passthrough/copy hook.

These are globals at the hook, not the renderer's frozen VSM allocation/enable,
actual OnePass pass choice, per-pixel light list or overflow. In particular the
MaxLightsPerPixel value does not prove a pixel reached the encoding limit.
All this evidence remains machine-side; the original primary image and compact
flicker model projection are unchanged.

Off uses its own tagged `SetByPreview` history entry. Normal/error/cancel cleanup
removes only that entry and its tag registration, allowing UE to recompute the
remaining history, including intervening same-value or higher-priority writes.
It does not overwrite the old value/flags. A higher command-line/code/console
nonzero setting is left intact and returns `viewport_shadow_override_unavailable`;
an already-zero higher-priority value needs no override. The normal details
contain `shadow_onepass_request` and `shadow_onepass_override` cleanup observations.
Render-thread propagation is queued; subsequent bound frames provide the actual
RT readback. Cancellation retains its normal terminal receipt rather than
inventing image/detail artifacts; request-scoped native logs record cleanup
value/flags, and a subsequent ordinary capture can observe the restored RT value.
Keep the named operation and materialized additional-artifact index. A/B/restore
images need comparable camera/render dimensions and lighting; absence of a change
in one sample does not solve a previously observed dynamic shadow problem.


### Read-only lighting conditions on the sampled View

`primary_view.lighting_runtime` and `frames[].lighting_runtime` in the same
additional JSON contain a small read-only GI/exposure condition snapshot. No new
request parameter, renderer override, configuration write or model field is added.

- RT `PreRenderView_RenderThread`: final-PP GI method/Lumen selection, relevant
  lighting/GI/exposure and exclusion ShowFlags, View state/reflection exclusions,
  actual feature level and shader platform. `render_thread_console_values` holds
  only registered RT-safe copies of `r.Lumen.DiffuseIndirect.Allow`,
  `r.EyeAdaptationQuality`, `r.EyeAdaptation.MethodOverride`, and the extended
  luminance-range control; unavailable values are null, never false/zero.
- `game_thread_conditions` travels with this same Family draw binding: actual
  `sg.GlobalIlluminationQuality` read on GT, its GT flags/time/frame, the separate
  `Scalability::GetQualityLevels()` GI result, and GT RHI name. The official getter
  may report saved quality while temporary editor quality overrides are active;
  do not substitute it for the live `sg` observation or read non-RT-safe `sg` on RT.
- `exposure_conditions` records the Family fixed-EV override and the final-PP
  auto/local-exposure selectors, bounds, bias, contrasts/detail and curve presence.
  These are inputs, not the current histogram, evaluated curves or final exposure.
  EyeAdaptation ShowFlag false can mean a clamped adaptation pass, not no pass.

A non-Lumen final-PP selection, zero Lumen Allow, disabled GI/Lumen flags or an
observed reflection/View-state exclusion can rule out the corresponding Lumen
diffuse path. Their absence does not prove it executes: renderer-private
platform/project/tracing-data gates, final pass selection and per-pixel GI remain
unobserved. A quality group alone does not prove Lumen is enabled or disabled.
The observation has no quality-control side effect; it does not make
`scalability.export` or a config update a runtime quality API.
### Captured-pixel flicker measurement

`viewport/v1` accepts `temporal_check: "auto" | "off" | "on"` (default `auto`).
For an ordinary native Lit Level image, auto uses one operation and the same
viewport to measure eight actual rendered samples across different Editor engine
frames. It performs the requested legacy warmup draws once, then four distinct
engine-frame warmup draws. The first four samples use adjacent engine frames;
the remaining samples are at least 50 ms apart. A roughly two-second optional
sampling budget can yield an unmeasured result; readback in progress is not
preempted. These counts do not guarantee temporal-history convergence.

The primary image is the last available native sample, without averaging.
Existing image/receipt fields remain. The only default model-facing addition is:

```json
"flicker": {"intensity_pct": 12, "area_pct": 0.8}
```

The numbers above are format examples, not measurements. Area is the union of
marked unstable native pixels divided by the valid native view pixels, not the
area of ROI bounding boxes. Intensity is the spatial 95th percentile of marked
pixels' RMS adjacent-sample maximum RGB-channel differences, on a normalized
8-bit captured-code scale, multiplied by 100. Equal-luma color changes count.
Zero/zero means no marked instability in this short valid window, not absence of
coplanar geometry or a guarantee against Z-fighting. Neither number identifies
TSR or any other cause. Incomplete sampling yields `"flicker":"未测"`;
incomparable view/conditions yield `"flicker":"无法比较"`, never numeric zero.

`off` keeps the old single-image behavior and returns the short unmeasured state.
`on` requests the measurement even for a different native view mode; unavailable
post-process/view evidence can make it incomparable. Auto does not add sampling
to asset previews, buffer captures, transform sheets or the separate explicit
viewport-sequence policy. Their original capture contracts remain unchanged.
No PIE, simulation, exposure/AA setting changes or independent-render fallback is
started for this measurement.

Actual rendered-view identity, AA/jitter, native/internal view rectangles,
per-sample timing, algorithm/mask counts, ROI/heatmap and limitations are retained
as operation-owned additional artifacts. The file artifact publisher places the
report beside the primary image. For `room.png` it uses `room_temporal.json`,
then `room_temporal#2.json` if the first name is occupied. Each receipt retains
the locator for its own report, including reports produced by older builds.
These details do not expand the default model
payload; only explicitly inspect/materialize `result.additional_artifacts` when
the details are needed. A requested sequence continues to retain its own raw
frames/sheet. Default ordinary images do not permanently store all eight frames.
The view observer can require a public post-process passthrough copy; that and
readback synchronization can change cadence and are recorded in the details.
Resource/evidence failure affects the optional measurement, not an otherwise
valid primary screenshot.

### Optional local mesh-overlap and camera probe

`viewport/v1` additionally accepts `depth_probe:"off"|"on"`, default `off`.
Ordinary images never move the camera. Explicit `on` reuses the stationary
window, then samples a fixed-eye local-yaw `A,+theta,A,-theta,A` trajectory in
different engine frames. Theta is computed from the actual projection for an
approximately one-pixel displacement at the image center. An additional static
A sample and the two returns establish a temporal noise envelope. The primary
remains a real native image at returned A, not an averaged or synthesized image.
The original `flicker` numbers describe only the stationary window.

In parallel, loaded component metadata is narrowed by the actual view and a
50m eye neighborhood before reading triangles: at most 128 shapes and 100,000
unique triangles, with a five-second mathematics budget. Real component world
matrices and ISM/HISM instance matrices are used. CPU-readable render-LOD
triangles are preferred; source LOD0 fallback, unresolved automatic LOD/Nanite,
WPO/PDO/displacement, masked/nonopaque/two-sided/overlay material boundaries are
reported as candidates or uncovered, not final rendered-surface confirmation.
DynamicMesh snapshots are supported; other unavailable providers remain explicit.
Hidden, unregistered and non-main-pass collision proxies are excluded. Bounds
only narrow candidates. The existing SceneAnalysis BVH and full polygon regions
provide positive-area same-facing overlap evidence; opposite contacts and
reliably enclosed caps are distinguished.
Uncaptured or unreliable neighbors whose bounds meet a candidate region leave
its exterior/enclosure classification unresolved. Their bounds only downgrade
certainty; they never prove containment or a geometry defect. Thus a partial
viewport scope cannot silently certify an exposed face through an unread solid.
The 0.01cm near-plane candidate range
does not guarantee depth competition. This is a local snapshot, not a whole-map
audit or a pixel-to-object identity buffer.

Only the explicit diagnostic adds a compact model field, for example:

```json
"depth_probe":{"status":"网格重叠已证","regions":2,"coverage":"8/8局部"}
```

These are format examples. `regions` counts per-pair connected exterior mesh
overlap regions, not unique defects or Z-fight causes. `疑似` and `未证实` do not mean clean; zero flicker
never exempts geometry. When a comparable nonzero pose response exists inside
confirmed projected overlap regions or reliable static near-face candidates,
`witness_area_pct` reports the actual pixel
union divided by valid native screenshot pixels. It is neither geometric cm² nor
`flicker.area_pct`. Registration uses actual fixed-eye projection and a return-A
noise envelope; texture/screen-space/dynamic effects can still explain residuals.
TAA/TSR/jitter or external upscaling leaves this approximate pixel witness
unpublished; geometry remains independent. No AA, exposure or objects are changed.

The short fields have different scopes:

| Field | Promise |
| --- | --- |
| `status` | An existential finding: at least one confirmed mesh-face relationship, only candidates, or no confirmation in this bounded snapshot. It is not a design-error verdict, rendered Z-fight cause, or completion/cleanliness status. |
| `regions` | Connected regions per object/instance pair surviving the local face/enclosure checks. One physical face can occur in several pairs; do not treat the count as unique user defects or sum their areas. |
| `coverage` | Prepared triangle-geometry shape rows / candidate component-or-instance metadata rows in the view/50m scope. It is not Actor count, visible pixel coverage, completed-pair percentage or whole-world coverage. `部分未证` preserves budget/provider/render/enclosure uncertainty and must not be read as a pass. |

Unresolved enclosure candidates are not silently added to `regions`; their
counts, references and per-face assessments remain in the additional JSON. A
component's bounds can intersect the view while its overlap region is offscreen
or too small to supply a comparable pixel center. Such geometric evidence does
not imply a visible defect or a measurable `witness_area_pct`; absence of that
field is not numeric zero. No reliable footprint yields the machine skip reason
`no_comparable_reliable_overlap_or_near_candidate_pixels`.

Sampling has a twelve-second soft operation budget and retains at most six CPU
pixel frames within 128MiB; otherwise camera sampling is skipped and bounded
geometry can still be reported. In-progress readback/polygon calls are not
preempted. If the user changes the camera, probing stops without restoring over
that new pose. Cancellation joins the operation-local CPU continuation before
cleanup completes. Restoring camera/configuration cannot restore render history.
An otherwise valid primary image remains available when diagnosis is incomplete.

Complete frame identities, matrices, per-region geometry, coverage limitations,
sampling/compute timings and retained-array bytes live in the same operation's
JSON additional artifact, never the compact projection. Explicit probing also
retains its bounded lossless native sample images; the report's
`depth_probe.raw_frames[].raw_artifact_index` indexes that same Result's ordered
`additional_artifacts`. Ordinary default screenshots still retain no raw sequence.
Keep the full `Result`
and public recovery name; `result.payload` alone is only a projection. After
`finish()` has stored and released a terminal receipt, a later
`client.operation.recover(saved_name).receipt()` can read that cached terminal
receipt and expose `result.additional_artifacts` for explicit materialization.
Do not recapture or finish an unrelated/released operation to fetch evidence.
Geometry arrays use exact-position welding for analysis; their indices are
local to that artifact, not MeshDescription vertex IDs or original render-buffer
vertex identities. The actual triangle positions, winding and complete world
matrix remain the evidence; collision geometry is not substituted.

For ordinary scene, in-scene material and lighting evaluation, select the native
`viewport/v1` policy (or `viewport-sequence/v1` for temporal observation). A size
limit or native failure is not a request to substitute an independent render;
there is no automatic SceneCapture/Level Sequence fallback. Explicit sequence
rendering remains available for its own camera and sequence tasks.

The native `capture` object records `display_state`: `game_view`,
`exposure_override_enabled`, `fixed_ev100` when that override is enabled, and the
actual `lighting`, `post_processing`, `eye_adaptation`, and `tonemapper` show flags
at capture. `display_state_unchanged` compares those controls before and after
the draw; capture observes them without setting exposure or Game View. For
viewport sequences the existing `capture.first_frame` contains this first-frame
observation. These fields are not a complete show-flag snapshot, resolved scene
post-processing settings, or a measurement of adapted exposure.
`display_gamma` and `scene_hdr_enabled` describe the native render target, not
the OS/display color pipeline. The existing realtime, requested view-mode and
extent restoration fields retain their separate meanings. Restoring controls
does not roll back temporal rendering history. To investigate a mismatch with
the user's foreground Editor, compare the same camera and display conditions;
a backbuffer artifact alone does not verify the displayed screen pixels.

## Transform-candidate visual preview

`policy:image-capture:transform-candidates/v1` is a current non-historical
policy. Its subject must be
`capture-subject:actor:<exact-actor-object-path>`, and `parameters.candidates`
contains one or more labeled transforms. Each transform may supply location, rotator,
scale, and `relative_to_original`; omitted transform components retain the
corresponding original component.

The policy captures the original plus every temporary candidate from the active
Level viewport and publishes one operation-owned frame sheet. It neither scores nor selects candidates and never
persists the temporary transforms. The mechanics restores Actor transform,
package dirty state, Actor selection, and any temporary viewport realtime
override on success or failure; success fails closed unless each restoration is
observed. After visual comparison, edit the Actor's declared transform fields in
its Level workspace and persist the selected value with `workspace.import_changes()`.
The managed workspace owns revision and identity; see [T26](t26_level_world_domain.md).

## Asset preview workspace capture

`policy:image-capture:asset-preview/v1` captures the selected asset's actual native
preview. Use `capture-subject:asset:<object-path>` and `parameters={"mode":"single"}`
or `{"mode":"sequence"}`; `target` optionally selects a named target from the
exported `preview/index.hjson`. Camera, environment and capture settings belong to
the asset workspace and are applied with `workspace.import_changes()`. Capture
does not import pending local edits or accept a second copy of these settings.

The current native adapter determines available groups and actions. Three-dimensional
previews use their own Editor viewport; Texture previews use their own image viewport.
Source-texture extraction and graph screenshots remain different observations.
Capture receipts distinguish requested positions from actual sampled/evaluated positions.
Both single and sequence consume the applied sampling plan. Native frame units use the
preview's own frame rate; Continuous preserves normal playback intervals from the native
range start, while Timeline directly evaluates a position and does not imply event history.
Niagara uses Realtime or Continuous. Actual frame deviation and simulation age are reported;
single-image `capture.sample` preserves exposure-time state separately from restored `end_preview_state`.
Capture-owned play/pause transitions preserve the configured playback rate. Continuous
restoration completes native play/pause before restoring the prior rate; an independent
rate change made during capture is retained. Explicit user playback actions keep UE's
native semantics.
`capture.RenderWidth/RenderHeight` temporarily set the same native scene viewport's
render extent. Both zero retain a positive native size; when the native extent is
zero, capture automatically initializes the same viewport from its window's monitor
work area (primary-monitor/1280×720 fallback and 4096-edge automatic bound as above).
One zero infers that axis from the native or, if unavailable, selected monitor aspect;
explicit positive dimensions retain priority. `capture.viewport_initialization`
reports the zero-size reason, size source, original/render dimensions and fixed-size
restoration. This is native viewport initialization, not an independent SceneCapture,
and does not promise matching prior exposure history or foreground pixels.
Capture restores the original extent and fixed-size flag without resizing the
Editor window. Native GPU dimension limits still apply, so use `native_width/height`
in the frame receipt as the actual sample size. These fields are not exported for
Widget Designer previews; those use their native `widget` size settings.
`capture.Width/Height` only resize the output image. Frame receipts distinguish
`requested_render_width/height`, `native_width/height`, `configured_width/height`
and final `width/height`; output interpolation is not additional rendered detail.
Realtime readback distinguishes the configured preference, sustained effective
state and native override reason. The existing `realtime_before_capture` also
includes one-off requested redraws; it is not the stored preference.
Native viewport sampling temporarily keeps the target eligible for Editor ticks
and requests short realtime frame windows, including when the Editor is in the
background. It restores its visibility delegate and realtime overrides without
changing global performance settings. `realtime_state_restored` compares the
configured and sustained states; outstanding one-off frames expire naturally.
`operation.finish()` collects the terminal receipt and releases staging. UAI retains
automatically allocated screenshot files for 24 hours from the operation's confirmed terminal
time, including images successfully published by a partially failed operation.
Client timeout and disconnect leave that clock unchanged. Use `artifact.materialize()`
within that window to keep a project-local copy, or request a specific `output_file`.
Caller-owned output paths and materialized copies stay available. UAI retires expired
internal images in the background while the Editor is open, including after restarting
it. A copy already in progress can finish. Older files without recorded publication
and terminal ownership remain in place.

## Image policy catalog

Image size, frame count, frame interval, warmup, padding and label scale follow
the caller's positive/nonnegative values. A requested `max_size` scales the
output to that caller-selected size. Pixel
buffers must remain representable by the native array and image types; format
quality remains a percentage. Defaults are choices for omitted parameters,
not maximum permitted values.

| Current policy on `capture.image.execute` | Observation and parameter route |
| --- | --- |
| `policy:image-capture:asset-preview/v1` | native asset preview, including animation and Niagara; `single`/`sequence` trigger with configuration in workspace `preview/` |
| `policy:image-capture:anim-blueprint/v1` | AnimBlueprint graph/window/viewport fields |
| `policy:image-capture:behavior-tree/v1` | Behavior Tree offscreen widget fields |
| `policy:image-capture:blueprint/v1` | Blueprint graph/window/viewport and restore fields |
| `policy:image-capture:control-rig/v1` | Control Rig capture target fields |
| `policy:image-capture:metasound/v1` | MetaSound graph image fields |
| `policy:image-capture:pcg-viewport/v1` | Actor framing and viewport image fields |
| `policy:image-capture:viewport/v1` | active Level viewport; view-mode, visualization, warmup, restore, format and output fields |
| `policy:image-capture:viewport-buffer/v1` | viewport buffer/depth/invert/format/output fields |
| `policy:image-capture:viewport-sequence/v1` | viewport frame-sheet sampling fields |
| `policy:image-capture:level-sequence/v1` | Level Sequence time/frame/sequence-sheet fields, optional motion authoring `draft` |
| `policy:image-capture:sound-cue/v1` | SoundCue graph image fields |
| `policy:image-capture:state-tree/v1` | StateTree offscreen widget fields |
| `policy:image-capture:texture/v1` | source texture mip/slice/format/statistics fields; distinct from native preview |
| `policy:image-capture:transform-candidates/v1` | temporary Actor transform comparison described above |
| `policy:image-capture:umg/v1` | WidgetBlueprint offscreen size/crop/region fields; optional `use_project_dpi_scale` (default false) applies the project viewport DPI rule at the requested capture size |

Every image policy publishes the available public capture metadata in
`latest_signal.payload.capture_receipt`. Fields retain their policy-specific meaning;
their presence does not imply that all policies expose the same rendering state.

Level Sequence capture evaluates the requested time and renders an independent final-color
camera surface. An active sequence camera supplies its native camera view, including projection
and post-processing. Viewport fallback supplies camera geometry; it does not copy the Editor
backbuffer, show flags or exposure history. The surface keeps a native view state for eye
adaptation, with a camera cut at each explicit sequence-time jump. This is not a higher-resolution
version of `viewport/v1`, and cross-policy images are not a controlled exposure comparison.
The receipt reports the render path, dimensions, frame times, camera sources, projection,
post-process blend and exposure-history scope. A frame with `uses_primary_artifact: true`
uses the primary image; otherwise `raw_artifact_index`, when present, indexes
`additional_artifact_refs`. Sheet-only samples have frame metadata without individual artifacts.
Internal output file paths are not part of the public receipt.

For an uncommitted Sequence motion edit, use the same asset subject and pass
`parameters={"draft": draft, "frames": [13.5, 14, 14.5], "width": 720, "height": 480}`.
Use the draft directory returned by `asset.open`. The capture applies its animation
edits to a transient Sequence and evaluates it against the current Editor World.
The receipt gives the actual display frame for each sample and reports cleanup.
The regular capture path uses the persisted Sequence when the draft is omitted.

To render a sequence from the same scene camera, set up the scene and framing once per view,
then submit the desired frames together. Each image keeps its requested resolution.

```python
result = client.capture.image_execute(
    subject_ref=f"capture-subject:asset:{sequence_ref}",
    policy_id="policy:image-capture:level-sequence/v1",
    parameters={"frames": frames, "width": width, "height": height,
                "create_frame_sheet": False, "write_individual_frames": True},
)
result.raise_for_error()
receipt = result.operation.finish(timeout=timeout)
receipt.raise_for_error()
payload = receipt.payload
if payload["lifecycle_status"] != "native_exited_success" or not payload.get("cleanup_complete"):
    raise RuntimeError(payload.get("error_code") or payload["lifecycle_status"])
capture = payload["latest_signal"]["payload"]["capture_receipt"]
for frame in capture["frames"]:
    image = (receipt.primary_artifact if frame.get("uses_primary_artifact")
             else receipt.additional_artifacts[frame["raw_artifact_index"]])
    image.materialize(str(output / f"{frame['sequence_index']:04}.png"))
```

Each frame reports its absolute player position (`actual_display_frame`) and elapsed sequence
time from the playback-range start (`actual_time_seconds`). The frame index and time supplied by
the caller remain available in `frame_index` and `time_seconds`.
For a Level Sequence, `target` records the requested camera selection. Check each
frame's `camera_source` and the receipt's `viewport_fallback_frame_count` before
using the frames for comparisons. A requested sequence camera can fall back to
the editor viewport. The top-level `camera_source` describes the first frame.

UMG capture renders design-time widget state and does not execute runtime Construct or input. It reuses a current generated class; only a missing class or a dirty/error Blueprint needs compilation. Repeated capture of an unchanged asset does not recompile its class or replace live PIE widgets. Its receipt records `dpi_scale`, `use_project_dpi_scale`, `widget_execution_mode`, canvas and crop separately from output resizing. Validate runtime interaction in PIE.

Design-time is the native Designer display contract, not a runtime screenshot:
in UE 5.6 the Designer's visibility setting controls visibility, so a widget whose
runtime `Visibility` is `Hidden` or `Collapsed` can still appear. This policy does not
execute PreConstruct or Construct. Use the PIE output surface for runtime visibility,
event-driven state and final interactive layout; keep Designer captures for the authored
design view. A difference between those two views alone does not show that the saved
WidgetBlueprint lost its property values.

Read a registered policy's exact request contract with
`ueagentinterfacecmd describe capture.image.execute --variant policy:image-capture:umg/v1`.
Add `--parameter parameters` to read only its parameter object, or `--pointer` to select a schema fragment.
The base command description lists available variant IDs; these contracts come from the plugin registry through the generated manifest and SDK.

For UMG, `capture_width` and `capture_height` are positive canvas dimensions in pixels
(defaults 1920 and 1080). Use `crop_mode: "full_canvas"` and omit `max_size` to retain
that complete canvas in the artifact. The default `auto_bounds` crops transparent margins;
`bounds_padding` adds nonnegative pixels and `bounds_alpha_threshold` selects the alpha cutoff (0–255).
For a pixel region use `crop_mode: "manual_region"` with
`region: {"x": 0, "y": 0, "width": 640, "height": 360}`. Coordinates originate at the
canvas's top left; the rectangle is clipped to the canvas and must retain positive area.
Supplying a region with the default crop mode selects manual cropping. `crop` is an accepted
alias for `region`; coordinate aliases are listed in the generated schema.
`format` is png (default) or jpg/jpeg; `quality` defaults to 90 (1–100).
`max_size`, when supplied, resizes the cropped output; it does not set the layout canvas.
`use_project_dpi_scale` defaults to false; true applies the project DPI rule at the requested canvas size.
Inspect the receipt's `canvas`, `crop`, `raw_width/raw_height` and final `width/height`
separately. The `asset-preview/v1` policy captures the configured native editor preview;
it is not the UMG offscreen canvas or a runtime interaction proof.

Slate widget rendering and pixel readback share `Core/EditorCapture/UeAgentSlateWidgetCapture`:
the render target stays strongly referenced through readback, and sRGB encoding occurs once.
UMG design-time, PIE output and Blueprint editor captures use this owner; the existing
Animation editor window helper also delegates to it. This does not turn the animation
sequence viewport policy into an editor-window capture. Alpha remains an output policy:
opaque scene/editor output uses the common image encoder's opaque-alpha option, while
UMG transparent output keeps its alpha.

The asset and actor subject forms are `capture-subject:asset:<object-path>` and
`capture-subject:actor:<actor-name-or-label>`. Supplying `asset_path` or `actor`
inside `parameters` is allowed only when it identifies the same subject. Actor
framing aliases (`actor`, `actor_name`, `actor_label`, `id`) are resolved in the
current Editor world before framing; conflicting aliases fail without moving the
camera. Duplicate names/labels require an exact object path or scoped discovery
name. This rule also applies to transform-candidate probes.

All image policies require an Editor process that can render. When
`FApp::CanEverRender()` is false, including `-NullRHI`, the operation fails
closed with `capture_image_rhi_unavailable:<policy_id>` before parameter
projection, screenshot mechanics, or asset-editor opening. There is no
non-rendering fallback and no image artifact. Use a rendering-capable owned
worker for image-product verification; NullRHI is valid only for the explicit
failure contract and for capture mechanics that do not require rendering.

## Local MP4 and comparison

`uai.video` is an optional local SDK layer over the image and audio operations below.
Install FFmpeg (libx264, AAC) and FFprobe on PATH for MP4 work. Neither is run at SDK
import. No browser, automatic upload, PIE session, asset apply or playback command
is needed to package existing footage.

```python
import uai

with uai.connect_project() as client:
    take = uai.video.capture(client, "tmp/uai/video/review/take.mp4",
        parameters={"frame_count": 8, "interval_frames": 2, "max_size": 640},
        audio_seconds=5, timeout=35)
print(take)
```

- `capture` defaults to the active viewport sequence (24 frames if unspecified).
  Select an asset with `subject_ref="capture-subject:asset:" + asset_path`. Apply
  the intended preview camera, playback, resolution and sampling settings first.
  The SDK requests sequence mode. For a Level Sequence camera pass the explicit
  `policy:image-capture:level-sequence/v1` and ordered `frames` with dimensions as
  above. Individual images are enabled and the sheet is off by default there.
- `uai.video.encode(receipt, output, speed=1, crop=None, audio_receipt=None, repeat=1)` reuses a
  successful completed image receipt. Both SDK outputs are new project-relative
  MP4s. Capture supplies both receipts when `audio_seconds` is set. It finishes and
  releases its own operations. A client-side failure never replays a UE request.
  If retaining the original observations for another edit matters, collect the
  explicit operations first and keep the receipts or materialize their artifacts.
- [PIE collections](pie_flows.md#game-sound-and-capture) carry their own optional
  offline game mix. Start PIE with `audio=True`. The encoder uses that interval's
  game clock, not a separate realtime submix receipt. The session stays paused
  during delivery. An unavailable recording is not a silent success.
- Use `r = uai.video.review(take, "tmp/frames.png", width=160, layout=(6,5))`
  with a finished capture, an encode result or a local path. Like `compare`, local paths
  are relative to the working directory. New PNG pages contain every decoded frame
  left to right, then down, without rotating the coded pixels or changing the rate.
  Read `r["pages"]` and `r["times"]` for the full list and display timestamps in
  seconds. Empty cells at the end of the last page contain no samples. Omitting
  the PNG gives timing without writing images. For a local player, call
  `uai.video.review(take, on_frame=show, width=160)`. Each call to
  `show(time_in_clip, jpeg_bytes)` supplies one encoded preview. Schedule
  presentation by differences from the first timestamp. No player is launched.
  Pages and JPEGs support an optional `crop=(left, top, width, height)` in
  source pixels before scaling. Both use FFmpeg without an image library.
  Add `on_rgb=callback` to receive
  `(time_in_clip, rgb)` once per frame at full coded resolution as a read-only
  uint8 NumPy array of shape (height, width, 3). Only this callback needs NumPy.
  Cropping and scaling never affect that array. Requesting both callbacks
  runs the RGB pass first, then the JPEG pass. Clip time includes speed
  changes. Check source times and missed exposures on
  the original capture. Review does not measure audio or decide visual correctness.
- For analysis during capture or encoding, pass `on_frame=callback` to either
  `video.capture` or `video.encode`. It runs locally as `callback(time_seconds, image_bytes)`
  once per distinct source sample before crop, retiming or repetition. The bytes
  are the original encoded image. No extra files or UE requests are produced.
  A callback exception interrupts encoding. Keep the original receipt when
  iterating on analysis so the same samples can be reused.
- For a silent loop, capture the half-open interval of one cycle. Omit the repeated
  endpoint and use a fixed framing that also loops. A positive integer `repeat`
  above one reuses those images and their measured intervals, including the
  median final hold. The result adds `repeat`, `cycle_seconds` at playback speed
  and `source_frames` per cycle. Only `frames` and `seconds` count all repetitions.
  Repeating a clip cannot validate in-engine motion across multiple cycles.
- Encoding uses actual sequence time, observed native preview time, or actual
  exposure time for realtime/live audio. Equal times collapse to the first frame.
  Split at clock resets. Video packet timestamps are checked against the measured
  offsets after speed scaling. The final frame is held for the median step. Results
  expose source `first`, `last`, `clock`, `max_gap`, `duplicates`, delivered
  `frames`, `seconds`, `size`, `audio`, `speed` and `path`. No fixed recording
  rate is inferred from the requested frame interval. The encoder reads individual
  published frames in place via a local manifest. A sheet alone cannot supply the
  source frames. Keep the publications available until encoding completes. The
  temporary manifest and staging files are removed. Original UE publications
  keep their existing ownership and lifetime. Automatic screenshot expiry does
  not apply to WAV or caller MP4s.
- Audio defaults to off. For realtime recordings set `audio_seconds` long enough for
  preparation, warmup and exposures. An optional `submix` selects an exact source
  below. Live sound uses the same Editor clock, with offset in sample frames rounded
  from `(sampling_start_seconds + first - first_callback_seconds) * sample_rate_hz`.
  Inspect `audio_offset_samples`, `audio_samples`, `sample_rate_hz`,
  `max_buffer_frames` and `max_callback_error_seconds`. Buffer scheduling and
  presentation latency limit precision. Missing coverage is reported, never filled
  with synthetic silence. A recorded stream can itself be silent. Independent seeks
  have no live audio correspondence.

```python
info = uai.video.probe(take["path"])
changes = uai.video.transitions(reference, limit=6)
pair = uai.video.compare([reference, take["path"]], destination,
    starts=[reference_start, take_start], duration=span, speed=0.5, audio=0)
```

These offline helpers use ordinary local paths. `transitions` ranks visual changes
on a 160-pixel-wide decode, preserving source cadence and presentation timestamps.
Use the returned zero-based frames and seconds to inspect the adjacent source
images. Fast motion can score highly too. The scores do not classify cuts or
automatic replays. An optional `duration` limits decoding to a prefix.
Comparison takes one or more
inputs from left to right. Each start and the shared duration are in source seconds.
Choose a single zero-based audio index or omit it for silent output. Optional
`crops` holds one `(left, top, width, height)` or `None` per input. The default
common height follows the shortest crop. Set `height` explicitly if necessary.
Use the same recognizable event once to set the starts. Motion before and after
that point retains the original timing differences. A cut between exposures starts
with the displayed frame. The common window ends at the shortest available video.
There is no motion interpolation. A one-input comparison produces a local cut.

## Media producers

`policy:media-recording:submix-wav/v1` accepts `media-source:audio-submix:master`
or an exact SoundSubmix object path after that prefix. An unresolved explicit
target fails; it does not select the master mix. `expected_duration` is in seconds.
Each operation owns a native submix buffer listener, including silent samples;
concurrent captures do not reset UE's shared recorder or each other. Cancellation
unregisters only that listener and exports samples already recorded. No native
samples reports `capture_media_recording_empty`, rather than publishing an empty WAV.
Normal completion uses the actual audio sample rate and frame count for the requested
duration; Editor ticker delays do not shorten the recording or pad missing audio.
The current Editor world selects the audio device at native start; this command does
not select a PIE world. Editor capture/render and their execution context resolve the
current Editor world for each new request, including after a map change.

`policy:media-recording:sound-preview-wav/v1` accepts `media-source:sound:<SoundWave-path>`
and exports imported PCM, without starting or stopping live recording. Both policies
use an operation-owned native WAV writer. Publication waits for its completed write,
including failure; file appearance alone is not completion. The common receipt and
release flow below applies to both.

## Lifecycle and evidence

The three commands share the T32 process-owned session registry while each
public request creates a new plan, authorization, service, and invocation
context. A successful start returns a handle in `start_result.operation`; it is not an artifact
terminal result. Advance a finite capture with `handle.resume()` until terminal;
`handle.status()` only observes. Read the receipt and materialize its artifacts before
`handle.release()`. Cancel and recovery details belong to the [T32 SDK flow](t32_long_running.md).
After release, a cached receipt or an already materialized file remains usable, but
the released handle cannot query the server or advance the operation. Unknown state
does not authorize replay of the initiating command.
Cancellation remains pending until native preview restoration completes on the game
thread. Staging cleanup failures are reported separately from capture/publication
failures and do not erase already published artifacts; a failed release is not a
successful resource release.

For an explicitly authorized batch of historical screenshots, use
`client.capture.image_retention(action="preview", before_utc=cutoff)`. Repeat to
`planned`, review the file count and image bytes, then call the same method with
`action="commit"`, `expected_images` and `expected_image_bytes` until `finished`.
The receipt counts actual PNG and marker removals separately. The [capture retention
contract](https://github.com/xianruiyang/UeAgentInterface/blob/v2026.12.31/docs/active/t44_capture_media_operation.md#historical-screenshot-maintenance)
defines the fixed directory, eligible owners and readback rules.
