**English** · [简体中文](README.zh-CN.md)

# UAI Python SDK and CLI · 0.8.0

Query a running Unreal Editor, edit HJSON drafts and read back saved assets. Use `ueagentinterfacecmd` for a single request and `import uai` for a script that needs several results.

**[Install the editor plugin and SDK](https://github.com/xianruiyang/UeAgentInterfacePak/blob/v2026.12.28/docs/INSTALL.md)** · [Complete source package](https://github.com/xianruiyang/UeAgentInterfacePak/releases/download/v2026.12.28/UAI-UE5.9.0-Win64-Source.zip) · [Choose an engine version](https://github.com/xianruiyang/UeAgentInterfacePak/blob/v2026.12.28/docs/UPGRADING.md)

Use `client.work()` and `uai.brief()` to reuse local results and inspect details on demand. [Read the eight-task token benchmark](https://github.com/xianruiyang/UeAgentInterfacePak/blob/v2026.12.28/docs/benchmarks/2026-12-28.md)

## Connect to UE 5.9.0

Start the [matching UAI 0.7.0 plugin](https://github.com/xianruiyang/UeAgentInterface/blob/v2026.12.28/README.md) in the editor. From this repository's root, run these commands with Python 3.10 or later. Substitute your project path.

```powershell
python.exe .\tools\sdk_environment.py install
python.exe .\tools\sdk_environment.py status
python.exe .\tools\sdk_environment.py cli -- --project 'D:\Games\Demo\Demo.uproject' exec project.summary
```

`status` should report `ready`. Look for `ok: true` in the last response. The installer keeps its dependencies under `.venv-sdk`. Open a new terminal inside the project to use `ueagentinterfacecmd exec project.summary` by name.

## Your first script

Save this as `check.py` and run `python.exe .\tools\sdk_environment.py run -- check.py`.

```python
import uai

with uai.connect_project(r"D:\Games\Demo\Demo.uproject") as ue:
    summary = ue.project.summary().raise_for_error()
    print(summary.payload)
```

Inside a project, `uai.connect_project()` finds the nearest parent directory with a single `.uproject`. Pass a file path when more than one project shares the directory.

## Edit an asset

1. Call `ue.asset.open(at=path)` for an existing asset. Use `ue.asset.find` to locate fields or discover what you can add.
2. Use `doc = ue.draft(opened, hit)` with a search result. Edit the selected value and call `doc.save()` on the draft document. This writes the local file only.
3. Submit the draft with `ue.asset.apply([opened])`. Inspect the status, any issues and the saved values before relying on a change.

## Reuse a result across scripts

This read-only query keeps a named copy of the result under the project’s temporary directory.

```python
import uai

with uai.connect_project() as ue:
    work = ue.work("tmp/my_task")
    result = ue.project.summary()
    work.check(result, save="settings")
    print(uai.brief(result))
```

Use `work.read("settings")` for the saved data. Query the editor again to verify live state. For authoring, `work.addable` looks up several candidates together and preserves ambiguous matches and misses.

## Installation options

- `install --with-animation` includes NumPy and SciPy. Run `status` to see what is installed.
- `uninstall` removes the environment and launcher owned by this installation.
- Already using a virtual environment? Install from this directory with `python -m pip install ".[authoring]"`. The [release page](https://github.com/xianruiyang/UeAgentInterfacePak/releases/tag/v2026.12.28) also provides a wheel. Install the `authoring` extra for HJSON and YAML support.

[Detailed SDK and CLI reference in Chinese](docs/PYTHON_SDK_AND_CLI.md) · [License](LICENSE)
