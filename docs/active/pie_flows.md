# PIE flows

Use the project runner's `project_uai_client()` to obtain `client`. The SDK owns
operation progress, receipts, release, and cross-process recovery. UE executes
the timeline; Python does not implement gameplay or a resident command server.

```python
session = client.pie.start()          # initialization, pause, Current HJSON
print(session.snapshot)              # entry only; reading HJSON is optional
result = session.run([
    {"type": "capture_start", "name": "walk", "interval": 0.25,
     "source": "pie_output_surface", "format": "png"},
    {"type": "input_key", "key": "W", "event": "pressed"},
    {"type": "wait", "duration_ms": 2000},
    {"type": "input_key", "key": "W", "event": "released"},
    {"type": "wait", "duration_ms": 1000},
    {"type": "capture_stop", "name": "walk"},
])
print(result.payload)
# Each capture/frame's artifact_index selects result.artifacts[index].
# materialize to a caller-selected project-relative destination when needed.
session.close()                      # end PIE when the task is finished
```

To choose the actual game viewport size, use
`client.pie.start("ui-check", viewport_width=1920, viewport_height=1080)`.
Each dimension is a positive physical pixel count; omitted dimensions default to
1280 and 720. The active renderer's maximum texture dimension applies. These are
session settings, independent of desktop DPI and saved Editor Play window sizes.
`pie_output_surface` reports the real viewport/image size; it does not resize a
capture to satisfy a request. Closing the session restores the Play window
preferences that existed immediately before native PIE shutdown.

PIE startup automatically compiles dirty Blueprints using request-local settings.
If the native compiler reports an error, UAI cancels before creating a PIE world;
it does not open a compilation confirmation or continue with broken Blueprints.
This applies to both `pie-debug/v2` and `pie/v1` runtime-preview policies. The SDK
preserves the terminal native diagnostic, including `pie_blueprint_compile_failed`,
the compile stage, full Blueprint paths, and available stored node messages. Use
`client.pie.recover(name).close()` to collect/release a failed launch's saved receipt;
inspect `cleanup_complete`. This requires the matching UnrealEd extension documented
in the Plugin's EnginePatches README; it does not change manual Editor play settings.

`run()` returns after the finite flow and pause/refresh attempt. Check `Result.ok`
and its `execution`, `results`, `snapshot`, and `diagnostics`. Failure retains
earlier values/images; it does not roll back game time or replay the flow.
Execution success is distinct from gameplay correctness and snapshot success.
Invalid static property paths/types are rejected before gameplay resumes; this
does not alter held input from the preceding successful flow. Dynamic array/map/set
membership is checked at its execution point, so earlier operations can create
the element. Cancellation is different: it clears the session's held input even
when received before resume. While paused, queued engine input is consumed when
gameplay next advances; clearing injection state does not invent a game tick.

Normal pause retains held keys/axes; explicitly release them in a subsequent
flow or close the session. Write waits in milliseconds (`duration_ms`). A wait
starts when it actually executes. Without a condition it lasts that much game time,
implicit following operations run after completion. Late dispatch never consumes
a later wait in advance. Optional `at_seconds` is an absolute game-time schedule
from this flow's start, so operations can run during a wait; equal eligible times
preserve declaration order. Legacy `duration` remains seconds for existing clients;
do not combine it with `duration_ms`. `execution.operation_times_ms` gives each
dispatched operation's `game_ms`, plus `wait_ms` and `completed_ms` for waits.
Screenshot
sets sample immediately, then at game-time intervals, and close automatically
at flow end. They do not extend the flow or capture during model think time.
Frame times are actual samples, not promises of exact engine-frame timing.
Active flows temporarily use UE's native CPU-throttling exemption so background
Editor execution is not reduced to its idle 3 FPS. The exemption ends with the
flow's terminal/cleanup path; it changes neither OS focus nor saved performance
settings. Native frame quantization and gameplay input processing still apply.
Startup keeps the world paused across a fresh unthrottled Editor frame, then
dispatches time-zero operations before the first resumed gameplay tick. A caller
does not need an extra delay merely to make a short initial key press observable.
Collections also expose an `overview` contact sheet through the same artifact
interface. Its thumbnails do not replace or reduce the original frames.
Artifact materialization reuses identical files and otherwise chooses a numbered
sibling by default; consume the returned file path. A local save failure does
not interrupt the completed flow: retry saving that artifact, not `resume()`
or another capture. See `PYTHON_SDK_AND_CLI.md` for exact-path conflict handling.

For another process, `session = client.pie.recover()` resumes custody of the
same session. After an interrupted `run()`, call `session.resume()` to collect
that flow before submitting new actions. Do not replay an uncertain write.
The optional session `name` distinguishes independently managed sessions;
per-flow checkpoint names are SDK-owned.

The SDK persists the terminal receipt before releasing an operation. If the
client stops between server release and local cleanup, `resume()` returns the
saved flow result without replaying it; `close()` can finish cleanup as well.
Recovery requires the same Editor session. A connection error, an Editor-session
mismatch, or a missing operation without a saved receipt remains unconfirmed.
Keep that custody for diagnosis rather than replaying an uncertain flow.

Terminal observation failure uses the same failure cleanup as execution failure,
before publishing the next Current snapshot. Cleanup errors remain separate from
the primary failure; a failed result alone does not prove cleanup succeeded.

Every image reports `source`. Camera images include their actual `view_transform`,
`fov_degrees`, `projection`, and the requested camera alias when present.
Elapsed wait time alone does not prove settled exposure. Compare brightness under
the same source, view, and scene state; different capture sources are not a
controlled color comparison.
Collections report `frame_count`, `missed_frames`, `failed_frames`, and `gaps`.
Frames carry `sample_index`, `scheduled_seconds`, and actual `game_seconds`.
The SDK derives `overview_index` and `gap_count` for each collection. Successful
frame sets include `first_frame_index` and a common `size` as [width, height]
when all observed frames have the same dimensions. Check gaps and status separately.
Late sampling skips missed slots on the original interval timeline and reports
them; it never creates duplicate images to fill time. A collection with gaps is
`partial`, even when the flow's operations themselves succeeded. A stopped
collection does not promise coverage beyond its requested end.

Use `uai.brief(result)` for the execution outcome, reads, collection overview indices,
misses and failures. Use `uai.video.encode(result, "tmp/take.mp4", collection="take")`
to review a completed run directly. Omit the name with one collection. This silent
path reads the existing images at observed game times, preserves time gaps and
reports the collection status and missed/failed counts. At least two distinct
observed times are required. Inspect `result.payload` for individual gaps,
operation times or incomplete results.

For static comparisons, `uai.video.encode(result, "tmp/check.png")` packs all
successful individual PIE frames into PNG pages, in collection and frame order.
Read `pages` left to right, top to bottom (at most 12 frames each). `collections`
lists names and counts, and `issues` retains gaps, failures and partial states.
For multiple runs, use `uai.video.encode([first, second], "tmp/check.png")`.
Frames remain in receipt order. Each count in `collections_per_receipt` indexes
the corresponding slice of `collections`. Issues include a zero-based
`receipt_index`. Optional `collection=` selects a named group in each run.
The SDK resolves frames in their own receipt and uses FFmpeg locally without
requesting another capture. It keeps aspect ratios and never overwrites a file.
For text and edge detail across states, reuse the same result with
`uai.video.encode(result, "tmp/detail.png", crop=(left, top, width, height))`.
Coordinates are in the original frame's top-left pixel space. The rectangle
must fit every selected frame. Pages show the original RGB pixels without
rescaling and fit fewer cells if needed. An oversized cell occupies its own
page. Keep the individual artifact indices for full-frame checks. Review motion
in MP4.

Capture submission, GPU readback and image publication are separate phases.
The world pauses at flow end while already submitted frames finish publishing;
that drain adds wall time, not game time. Collections and successive single
captures reuse idle capture resources within the flow.
`capture_in_flight` gaps mean the preceding frame was still being processed;
`sampling_delayed` means game time passed scheduled slots. Neither is filled by
repeated images. `game_seconds` records the submitted world state; per-frame
`submit_seconds` measures synchronous submission, `readback_seconds` is elapsed
submission-to-pixel-consumption latency (including ticker/terminal snapshot work,
not isolated GPU time), and `processing_seconds` measures background publication.

Property operations are optional. While paused, use
`session.refs("alias substring", "PropertyA", "PropertyB")` for exact top-level refs
in Current HJSON, keyed by alias then property. Matching is case-insensitive.
Use `player.pawn` or `player.controller` to follow a published player reference.
Append `.root_component` to that selector or an actor alias fragment to select
the actual root. For example, `session.refs("player.pawn.root_component", "RelativeLocation")`
tracks the possessed pawn's root even if several actors own components of the same class.
An attached root's relative transform is in its parent's frame. No matching
relationship returns no candidates. Requery after possession changes.
Omit property names to inspect all top-level fields on matched objects. Resolve
ambiguous instances before use. For repeated reads, put
`*session.sample(ref1, ref2, count=4, interval_ms=80)` in the step list. This
expands to property reads separated by three waits, with no initial or trailing
wait. Ordinary flow limits apply. A single sample needs no interval.
`uai.brief(result)` groups consecutive successful scalar reads into rows of
game time, first operation number, then one value per consecutive operation.
The original result retains every typed sample and its timestamp.

For a transition with uncertain timing, put `until` on that same wait. Use the
published property reference. Select a scalar component of a struct with its
reflected field name, for example `x = dict(location_ref, path=[{"field":"X"}])`.

```python
{"type":"wait", "duration_ms":1500, "until":{"ref":x, "op":"changed", "value":30}}
```

Sample on dispatch and on game ticks. Continue on the first match or at the
duration limit. A result with `type=wait` reports `matched`, `actual` and
`game_seconds`; check `matched` even on a successful flow. A missed condition
does not skip any subsequent step (including input releases). Absolute schedules
are unchanged. Numeric comparisons are `lt/le/gt/ge/eq/ne`, booleans use `eq/ne`.
`changed` returns `initial` and compares the absolute difference from dispatch
against a positive numeric value, or any change for a number or boolean if omitted.
Conditions sample game states and can miss transitions completed between ticks.
Use the same property units and field names as for `property_get`.

For deeper paths, copy a `ref` from Current HJSON:

```python
result = session.run([
    {"type": "property_get", "ref": ref},
    {"type": "wait", "duration_ms": 200},
    {"type": "property_set", "ref": ref, "value": new_value},
    {"type": "property_get", "ref": ref},
])
```

`ref` is `{alias, property, path}`. Path segments are `{field: name}`, `{index: n}`,
`{map_key: encoded_key}`, or `{set_value: encoded_value}`; values use the shared
property codec. Array indices mean execution-time positions. The operation target
uses a direct session alias, never an implicit chain that can switch targets.
Inside a property value, live world objects use `{alias: "..."}`; asset/class
references use the shared `{path: "..."}` shape. Unloaded soft paths remain lazy.
`null` or `{path: null}` clears a reference. The same rules apply inside containers;
an `unavailable` observation is not a writable reference.
After the native update, `property_set` verifies the explicit input using the same
property codec. A readback failure does not imply rollback; inspect the current
state before deciding whether to retry. A set element is selected by its value:
after editing it, subsequent operations must use the updated `set_value` selector.
Writing a reflected property does not implicitly invoke native behavior such as
character movement or teleportation. When gameplay maintains that state, judge
the result after gameplay advances, not only from an immediate read after write.

Current HJSON refreshes globally; the small returned reference update list tracks
used references and their necessary structure, not numeric changes. Use
`watch_refs=[ref]` / `unwatch_refs=[ref]` with `run()` for explicit interests.
Ordinary visual tests need no property operations or full snapshot reads.

Computer input uses the same timeline:

- `input_key`: UE key name, `pressed`, `released`, `repeat`, or scalar `axis`;
  mouse buttons also accept `double_click`.
- `input_pointer`: either `position: [x,y]` in the target PIE viewport's pixels
  (top-left origin, right/down positive), or one-shot `delta: [dx,dy]`.
- `input_scroll`: one-shot vertical wheel `delta`, positive upwards.
- `input_text`: Unicode `text` for the currently focused PIE text widget.

Held buttons plus pointer movement form dragging. A widget under the PIE viewport
can request capture on press or double-click even when the Editor is in the
background. Only the PIE virtual user receives that capture. For a button that
clicks on release, check `root.input.has_pointer_capture` while held and verify
the resulting UI change after release. Keyboard focus alone does not confirm a click.

Physical key events and text are distinct. These routes do not move the OS cursor,
change OS window focus, or read the system clipboard. Horizontal wheel, touch, XR
and operating-system IME composition are not currently implemented routes.
Current HJSON's `root.input` reports held input, focus/capture facts and pointer
coordinates. Its `key_catalog_path` points to the separately stored UE key
catalog for on-demand lookup; registered device keys do not imply that every
hardware-specific route has been implemented.

Native operation details and capture-source parameters, including the exact
`scene_camera.view_transform` vector encoding, remain in the
[Plugin public contract](https://github.com/xianruiyang/UeAgentInterface/blob/v2026.12.29/docs/contracts/long_running_session_public_commands.md).
