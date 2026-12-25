**English** · [简体中文](README.zh-CN.md)

# Use UAI from the terminal

[Install the SDK](../README.md) and open a terminal inside your UE 5.6.1 project. These commands show the local parameter schema, probe the running editor and read the project summary.

```powershell
ueagentinterfacecmd describe asset.find
ueagentinterfacecmd connection probe
ueagentinterfacecmd exec project.summary --format json
```

Run from elsewhere with `ueagentinterfacecmd --project D:\Games\Demo\Demo.uproject exec project.summary`. A standalone connection file can be passed with `--connection` instead of `--project`.

For commands with parameters, choose one of `--params-file`, `--params-stdin` or `--params-json`. Use a UTF-8 JSON file to avoid shell quoting. Output is compact by default. Use `--format json` for programmatic reads or `--report result.json` to save the complete response.

The `uai` Python package and the `uai_cli` command share the same client. [SDK examples](../README.md) · [Detailed reference in Chinese](../docs/PYTHON_SDK_AND_CLI.md)
