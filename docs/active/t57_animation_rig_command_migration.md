# Animation rig commands through the default SDK

For unknown command names or parameter shapes, follow [public command discovery](../PYTHON_SDK_AND_CLI.md#command-discovery).
To create an IK Rig or an IK Retargeter, select an item from the native destination-folder menu. The following example uses the public SDK with a connected client and an empty target package.

```python
menu = client.asset.find(at={"folder": folder}, want="addable", text="IK Rig", template=True)
menu.raise_for_error()
[rig] = menu.payload["items"]  # a unique creation candidate in the requested folder
opened = client.asset.open(at=package, create=rig["create"])
opened.raise_for_error()
# Edit rig.hjson in the opened draft and save the file. Set preview_mesh for an IK Rig
# or rigs.source and rigs.target for an IK Retargeter.
client.asset.apply([opened], mode="check").raise_for_error()
client.asset.apply([opened]).raise_for_error()
client.asset.open(at=package).raise_for_error()
```

For native skeleton import, shape-library construction and IK auto-generation, the SDK exposes the following operations.

```python
client.animation.control_rig_asset_create(...)
client.animation.control_rig_shape_library_asset_create(...)
client.animation.ik_rig_definition_auto_generate(...)
```

The exact CLI uses ueagentinterfacecmd with the current command name and one JSON
parameter object. No task-specific generated projection remains active.

Creating a Control Rig from a skeleton imports the bones, records the source and recompiles its VM. The shape-library constructor leaves the default mesh empty. The Content Browser factory fills the default mesh, material and color parameter. The separate Animation Layer Interface factory creates an interface Blueprint. Choose the asset draft for ordinary Control Rig graph and hierarchy edits. For Skeleton and shape-library edits, first query the writable scope of the asset. Transforms and
axis/chain data explicitly carry semantic_frame_id, write/read/verify frame,
unit, basis_evidence, and conversion_chain. The SDK does not infer rig or
spatial business.

Control Rig hierarchy local, control offset, and shape transforms can change
slightly on saved readback because UE persists their compact representation.
The native serializer can round components to float precision or elide
near-identity components; import verification follows that storage behavior.

Write success requires native compile/settle where declared, terminal
projection, and independent persisted readback after reload. Invalid skeleton,
bone, hierarchy, graph, shape, chain, axis/frame, compatibility, or stale
revision fails before mutation. Unknown state requires reconciliation. Cleanup
removes only owned rig/retarget/skeleton fixtures and verifies absence.
