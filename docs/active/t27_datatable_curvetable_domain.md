# T27 DataTable/CurveTable domain through the default SDK

For an existing DataTable or CurveTable, open its package and find the row
using the returned draft.

```python
opened = client.asset.open(at=package).raise_for_error()
matches = client.asset.find(at=opened, text=row_name).raise_for_error().payload
# Select the intended row by its file and key. Edit and save the local draft.
result = client.asset.apply([opened]).raise_for_error()
```

Check the returned readback before continuing. Edit the exported
property and row structure directly; do not assume a fixed `table.hjson`
filename or modify hidden workspace metadata. Use the current generated
query methods or a fresh draft if you need to check a particular value.

The SDK transports the workspace; parsing, row types, change planning and
persistence belong to the server. Current DataTable/CurveTable behavior and
remaining creation boundaries are documented in the
[plugin domain contract](https://github.com/xianruiyang/UeAgentInterface/blob/v2026.12.31/docs/active/t27_datatable_curvetable_domain.md).
See [SDK workspace usage](../PYTHON_SDK_AND_CLI.md) for file and inline input.
