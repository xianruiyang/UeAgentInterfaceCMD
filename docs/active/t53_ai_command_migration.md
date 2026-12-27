# AI commands through the default SDK

Use `asset.find` with `want="addable"` for both asset creation and member templates. Open the chosen folder candidate with `asset.open`, edit the HJSON and publish with `asset.apply`. The AI provider owns native configuration and persistence.

For Blackboard, select `["blackboard","blackboard_keys"]` and supply `where.names` with native type names or labels. Reuse the exact returned key class, use the entry key as the user-defined key name and retain any explicit settings. Existing keys can be queried as `blackboard_key`. Do not derive class paths from another key.

For StateTree, choose a schema for `create.inputs.schema`. The folder template lists loaded native choices. At `["state_tree","items"]`, query top-level states, colors, bindings and global nodes. Append an existing state alias for child states, transitions and local tasks or conditions. Append a transition alias to the collection for transition conditions. The template supplies the native placement and parent. Bindings require source and target aliases and their relative property paths. Property functions use the receiving item followed by `properties` and the field name, keeping the paired binding from the template.

Success requires native compile/settle where declared, terminal projection,
and independent persisted readback after reload. Invalid class, schema, graph,
key, hierarchy, definition, or stale revision fails before mutation. Unknown
state requires reconciliation. Cleanup removes only owned AI fixtures and
verifies absence independently.
