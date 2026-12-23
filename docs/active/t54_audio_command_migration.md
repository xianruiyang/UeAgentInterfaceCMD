# Audio commands through the default SDK

Select MetaSound Source, Sound Cue or Texture Graph in the destination folder. Open its creation draft, optionally edit the graph and commit with `asset.apply`. Explicit compiled-state operations remain `metasound.graph.compile_settle` and `sound_cue.graph.compile_settle`. The native providers own graph initialization and validation.

Success requires native compile/settle where declared, terminal projection,
and independent persisted readback after reload. Invalid class, graph, node,
link, relation, root, interface, default, or stale revision fails before
mutation. Unknown state requires reconciliation. Cleanup removes only owned
audio fixtures and verifies absence independently.
