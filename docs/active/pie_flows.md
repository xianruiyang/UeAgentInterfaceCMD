# PIE flows

Use `client = uai.connect_project()` in the project. UE simulates input, advances
the game and pauses it. The SDK owns continuation, receipt collection and release.
The same paused session supports three different uses. Choose by the evidence
needed. `session.run(steps)` does not add any media. For an input or property
check, omit audio and capture steps. The snapshot selector controls returned
state, not screenshots. Use `play` to request a player view, or capture only
the part of a scripted check that needs visual evidence.

## Play from the screen

```python
import uai
client = uai.connect_project()
session = client.pie.start("visit", snapshot="player", audio=True)
initial = session.play()  # paused player surface including HUD
```

Look at that frame before deciding what the player should do. Use the game's
actual bindings. To continue from another script recover the same name.

```python
session = client.pie.recover("visit")
tap = session.part("K", 120)
turn = session.part(ms=450, look=(35, 0))
clip = session.play(tap, turn)
print(clip.summary)
for seconds, picture in clip.images():
    show_image(seconds, picture.read_bytes())  # host image renderer
if clip.audio:
    play_sound(clip.audio.read_bytes())         # host WAV player
```

`part(keys, ms, look=(dx,dy))` returns a plain step list, with a press for each
key, time for movement and releases in reverse order. The look pair is the
total relative motion spread over game ticks. Omit it for a straight hold,
or omit keys for a turn or a timed observation such as `part(ms=300)`.
Use a timed part when you know the duration. When new feedback determines
when to release, change only the keys whose state changes. For example,
make the following calls at separate decisions using the game's own binding.

```python
session.play(dict(type="input_key", key="K", event="pressed"), session.part(ms=500))
session.play(session.part(ms=500))   # still held, no new press
session.play(dict(type="input_key", key="K", event="released"), session.part(ms=300))
```

Successful pauses retain keys. Other keys can have independent lifetimes.
Do not list a held key again in a timed chord as that chord will release it.
Reuse the lists in another run after checking the starting view. No recording
or saved route is executed automatically.

If the next decision depends on new feedback, try
`session.play(dict(type="input_key", key="K", event="pressed"), watch_ms=3000)`.
The optional wait runs **after** the specified input. It can end on an abrupt
image change, motion settling or a distinct sound in the enabled game mix.
The bound is in game milliseconds. `clip.summary["feedback"]` is `visual`,
`settled`, `audio` or `limit`. When present, `feedback_seconds` is the cue time
relative to the start of this turn. Async delivery can put the pause after
the cue. Inspect the images and sound to interpret it. A cue has no gameplay
meaning by itself. For exact timing use fixed parts without a watch.
A successful pause leaves any held keys down until explicitly released.
The option applies only to a live player observation, not a file or another
camera. It does not create a track or enable audio.

Call `play(*parts)` with these lists or individual key, pointer, scroll, text
and ordinary wait steps. One call submits one flow, ending at the next
decision. With no input the game stays paused. A timed turn returns an
`Observation` with independently decodable images, audio when enabled, real
timestamps, and a full-size terminal image. `clip.images()` selects compact
views using temporal coverage, visible changes and transients in the game mix.
When a host preview would need multiple pages, the bridge may use FFmpeg to
resample the entire listening copy at a lower rate, preserving the channels.
`preview_hz` reports that rate. A review with `original:true` or `dense:true`
uses the original audio. The saved WAV and SDK handle always retain the source.
Select a time range with
`clip.images(dense=True, full=True, start=0.4, end=1.2)` for every available
full-resolution image, including the stopped state if it falls in that range.
The sound, when requested, covers the whole turn. No selection reads actor state.

The optional Windows host bridge (`py -P -X utf8 -m uai.pie_player --bridge`)
uses the Windows `py` launcher on each turn. It needs a PowerShell host where
`py` selects Python 3.11+ with UAI installed. If your SDK is in a separate
environment or you use Python 3.10, use the Python examples above through
[`sdk_environment.py run`](../../README.md#your-first-script).
The bridge keeps archive, frame rate and pacing with the named session. Request audio
explicitly at start. Further actions need only the inputs and any overrides.
A final options object such as `{watch:3000}` maps to `watch_ms`.
The bridge uses `images(adaptive=True)` for a smaller decision frame on
quiet stops. The full frame stays in the archive. Local `review` with
`{last:true}` returns the original terminal exposure. `{crop:[x,y,w,h]}`
uses original viewport pixels on the last requested frame and needs FFmpeg.
Both omit sound unless `sound:true` is requested. A regular motion review
still includes available sound. Only local review needs a previous directory.

Use `clip.save("tmp/visit/turn")` to archive the original samples under a
new project-relative directory. Reopen them locally with
`from uai.pie_observation import Observation` and
`clip=Observation.open(client,"tmp/visit/turn")`. For motion review call
`uai.video.encode(clip.receipt,"tmp/visit/review.mp4",collection="play")`.
Use `view="tmp/visit/new.mp4"` when you need a new lossless-source recording,
or `view="tmp/visit/now.png"` for a single PNG. MP4 needs at least two distinct
exposures. `session.last_result` retains the receipt even on delivery errors.
Retry delivery locally. Avoid resubmitting player input.

For absolute schedules, simultaneous captures or debug operations use `run`.

## Observe existing cameras

`views = session.cameras()` returns aliases, owners, registered camera
components and basic lens/pose information for this PIE world. Pick the alias
from a row and pass it as `camera=alias` to `play` for a PNG or MP4. This renders
the evaluated camera independently without changing the player's view target.
A camera attached to an actor, pawn or rig is selectable even when the owner
is not a CameraActor. The primary camera of a CameraActor retains its actor
alias. Check the capture's evaluated view for the actual composition. UI is
only present on the player output surface.

## Inspect or change the PIE world

Use `session.run([], snapshot="world")` to publish the full Current HJSON without
advancing gameplay. Use its actual aliases, typed references, property operations
and actor transforms for diagnosis or controlled setup. Call
`session.run(steps, snapshot="player")` or simply return to `play` to avoid a
world export on every turn. A different snapshot scope controls the data
published after the flow, not access rights or the results of prior edits.
`start()` without a scope retains the original world export for existing tools.
An empty flow, unscheduled stills and immediate property reads alone keep the
game paused. They still refresh the session revision. Reuse the SDK handle.
Do not count modified state, an observer camera or debug injection as proof of
unaided play.

## Game sound and capture

Both runtime-preview policies use a non-activating hidden PIE window and
request-local play settings. Normal play uses session-local routed input.
Recording never captures desktop audio, microphone or the Editor mix.
Start with `audio=True` for a private non-realtime UE mixer. The default is off.
Within an enabled session each recording inherits that choice. Set
`audio=False` on a single `play` movie or `capture_start` for silent output.
To switch a silent session to recording sound, start a new session with audio
enabled. A conflicting request is reported before player input.

```python
result = session.run([
    dict(type="capture_start", name="walk", interval=.1,
         source="pie_output_surface", overview=False),
    *walk, dict(type="capture_stop", name="walk"),
])
print(uai.video.encode(result, "tmp/visit/walk.mp4", collection="walk"))
```

The per-collection WAV is an ordinary artifact selected by `audio_index`.
The audio block gives sample rate, channels, peak, sample count, game start/end
and device rounding error. All cameras share one advancing game clock.
Neither pause/decision time nor file publication advances the mix.
MP4 encoding takes the matching mix automatically, uses measured sample times
and the collection close time, and retimes sound with video. A live audio
receipt cannot be substituted. A zero peak reports silence, not evidence of
an audible effect. Unavailable, missing or out-of-time audio is diagnosed
rather than replaced with a different source. Explicit silent clips can loop.

## Session lifecycle and timing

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
By default raw collections also publish a contact sheet. Use `overview: false`
to skip thumbnail work and the extra artifact. Its thumbnails do not replace or reduce the original frames.
Artifact materialization reuses identical files and otherwise chooses a numbered
sibling by default; consume the returned file path. A local save failure does
not interrupt the completed flow: retry saving that artifact, not `resume()`
or another capture. See [the SDK reference](../PYTHON_SDK_AND_CLI.md) for exact-path conflict handling.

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
A timed `play` captures 12 frames per game second by default. On long ticks
`paced=True` limits each step of the target PIE world to the next exposure or flow end during recording, subject to engine time-step limits.
This can cost wall time. Use `paced=False` for unpaced profiling. Raw
`run` collections keep unpaced per-frame PNGs unless requested otherwise.
`delivery="observation"` uses JPEG and `delivery="movie"` uses PNG in indexed
chunks. Both default to pacing, skip the contact sheet and preserve individual
image handles. The terminal observation has its own timestamp and is excluded
from scheduled counts. Check actual spacing as well as missed slots.
`sampling_delayed` means the game passed a scheduled time. With
`capture_in_flight`, inspect `stage` for readback or processing pressure.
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
to review a completed run directly. Omit the name with one collection. The encoder
reads the existing images at observed game times, preserves time gaps and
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

## References and debug reads

From player or camera mode a lookup requests the paused `references` index.
It stores names once per class and does not encode the values of unrelated
properties. Reads and writes still resolve live objects. A full `world` snapshot
also supports these lookups. For one unambiguous field use
`session.ref("player.pawn.root_component", "RelativeLocation")`. For discovery use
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

Use `ref` with an optional nested path. If `v = read_row["value"]` contains the
type descriptor and encoded payload, `property_set` takes only `v["value"]`
(for example `{"literal": 70.0}`). To write a complete typed value back to the
same property, use `property_write` with `value=v`. Sample the result immediately
or advance only as long as needed to observe gameplay behavior.

```python
result = session.run([
    {"type": "property_get", "ref": ref},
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

Current HJSON refreshes in the selected scope. The small returned reference update list tracks
used references and their necessary structure, not numeric changes. Use
`watch_refs=[ref]` / `unwatch_refs=[ref]` with `run()` for explicit interests.
Ordinary visual tests need no property operations or full snapshot reads.

## Player input timeline

- `input_key`: UE key name, `pressed`, `released`, `repeat`, or scalar `axis`;
  mouse buttons also accept `double_click`.
- `input_pointer`: either `position: [x,y]` in the target PIE viewport's pixels
  (top-left origin, right/down positive), or relative `delta: [dx,dy]`. Optional positive
  `duration_ms` on a delta splits it over game ticks and advances the sequential
  cursor like a wait. Without duration the delta is delivered once.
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
[Plugin public contract](https://github.com/xianruiyang/UeAgentInterface/blob/v2026.12.31/docs/contracts/long_running_session_public_commands.md#bounded-pie-runtime-scenario).
