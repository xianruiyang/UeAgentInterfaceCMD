# AI commands through the default SDK

Create Behavior Tree, Blackboard, EQS, Smart Object and StateTree assets by finding their destination folder candidate and opening a draft. Supply the StateTree's `create.inputs.schema`; the native AI component schema is `/Script/GameplayStateTreeModule.StateTreeAIComponentSchema`. Edit native nodes, keys, slots or state hierarchy in the business files and commit with `asset.apply`. The AI provider owns native configuration and persistence. `ai.behavior.candidates` exposes domain-specific prototype selection.

Success requires native compile/settle where declared, terminal projection,
and independent persisted readback after reload. Invalid class, schema, graph,
key, hierarchy, definition, or stale revision fails before mutation. Unknown
state requires reconciliation. Cleanup removes only owned AI fixtures and
verifies absence independently.
