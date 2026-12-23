# T19 PCG HJSON domain

Create a PCG Graph by passing its folder candidate to `asset.open`. Edit its default graph as needed and submit the draft with `asset.apply`. Use the graph location with `asset.find(want="addable", template=True)` for ordinary nodes. The native `pcg.node.candidates` prototype description is available for selected settings and action forms.

## Existing content-graph workspaces

T13 remains the sole common recursive initialization authority. T19 registers
only PCG root, node, endpoint, and parameter initialization contracts and
consumes that shared seam; it does not create another recursive dispatcher.

The earlier explicit inline carrier creates a missing root before subsequent workspace edits. The target determines its package and name. Its provider owns the native PCG graph construction.

For an existing graph, export its `llm_authoring` workspace, edit the visible
graph `nodes`, `connections`, or declared properties, and import that directory.
The hidden manifest owns identity and concurrency state. Keep existing entries
when adding a node; the example below shows only the new `nodes` member.
The semantic projection uses the existing PCG graph mechanics; callers do not
construct native operation envelopes or edit hidden metadata.
For node properties, edit the exported `categories` in that node's
`properties.hjson`, then import the same workspace. Unedited settings and
resolved connections are preserved. The existing-asset update and failure
restoration contract is maintained in the [plugin domain documentation](../../../Plugins/UeAgentInterface/docs/active/t19_pcg_domain.md).
Keep the exported compact value shape when adding container entries such as
`PointsToCreate`. New entries use native defaults for omitted members; existing
entries retain omitted values. Read-only members do not need to be supplied.
For root properties such as `bLandscapeUsesMetadata`, edit the root object's
exported `properties.hjson` using the same category/type/value structure.
Import that workspace to apply root and node edits together.

Native update reports an unavailable PCG compiler and preserves its synchronous
errors/warnings. An unchanged compile result is valid; graph compilation does not
prove that a component has generated output.

## Candidate-to-authoring chain

`pcg.node.candidates` constructs the native PCG Editor graph context for the
target `UPCGGraph` and enumerates its background right-click menu through
`UEdGraphSchema::GetGraphContextActions`. The public result is the complete matching view of
that complete native action owner, not a global `UPCGSettings` class catalog.
The ordinary model-facing result is `{"names":[...]}`, with deduplicated readable
names of matching native actions. Internal action identity, presentation metadata, action kind,
revisions and native paths stay on the machine side. Search
coverage and creation coverage are separate: the complete background menu is
searchable, while only `FPCGEditorGraphSchemaAction_NewNativeElement` is
currently enabled for creation.

For one selected node, optional `describe={"name": "<returned name>", "fields": [...]}`
reports `description.creation.supported/reason`, including unsupported actions,
and returns available editable settings in the workspace descriptor shape. It uses the
same native preconfiguration as creation on a transient settings object, without
adding a node to the target graph. See [selected candidate defaults](candidate_properties.md)
for shared fields and instance-dependent boundaries.

Native menu aliases with the same creation inputs share an identity. Search keeps
each alias's name and metadata, then emits one representative per matching
creation input; either original name remains valid for description and creation.
For supported native actions, equivalence includes the settings class and both
the preconfiguration index and label. Different creation inputs are not merged;
an identity collision between them remains an error.

Query results also deduplicate original names; names do
not acquire scope suffixes. The minimal HJSON selector is
`candidate: {name: ...}`. If the service returns `candidate_ambiguous`, keep
that original `name` and copy a short selection from `choose` into `select`.
PCG uses readable native settings semantics when they distinguish the actions.
The shared resolver rechecks the selection against the current native context;
stale choices return `candidate_selector_invalid`. The SDK's public
`Result.error` retains the original `code`, `name` and available `choose`
through ordinary directory import. Do not copy the complete search row, a settings class path, an
internal revision, the semantic node identity, or placement into `candidate`.

```hjson
nodes: {
  MyGrid: {
    candidate: { name: "<exact name returned by node_candidates>" }
    position: [160, 96]
  }
}
```

Preflight re-enumerates the same native graph context and resolves one exact
action. Commit re-enumerates again and invokes that action's public
`PerformAction`; it does not map the selector to a second settings-class
constructor. The returned native node supplies the immediate committed state,
which is then checked through save, unload/reload, and independent readback.
Missing, ambiguous, wrong-context, unsupported-action, or non-conjunctive
selectors fail before the first planned write.

## Lifecycle and readback

Use the node alias from a fresh ordinary export with
`client.content_graph.compound(target, input={"section": "items", "options": {"items": [alias]}})`.
Node reads share the export snapshot and common graph projection, including
`name`, native `node_type`, authored title and position. Request
`fields: ["name", "node_type", "pin_interface"]` when the current Pin interface
is needed; the default item response omits that larger field. Its `pins[].alias`
uses the same shared projection as exported HJSON connection endpoints.

Both root creation and mutation must complete the real mutation, settled compile
state, saved package, unload/reload, and independent persisted `ContentGraphRead`
snapshot. Their public success result is a short business projection containing
the terminal status; revision, persistence receipt, and
readback evidence remain server-owned lifecycle facts. Unsupported schema/root/operation combinations,
stale revisions, target mismatches, invalid candidates, and lifecycle failures
fail explicitly without a legacy fallback. `content_graph.export_workspace`
publishes the registered PCG Graph authoring workspace. Semantic-directory
import includes declared root UObject properties and the native graph
projection; it is not limited to root properties.
