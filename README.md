**English** · [简体中文](README.zh-CN.md)

# <img src="https://raw.githubusercontent.com/xianruiyang/UeAgentInterfacePak/main/docs/images/uai-mark.svg" alt="" width="42" height="42" align="middle"> UAI · SDK and CLI for HJSON editing

Open a local HJSON draft, look up the fields, nodes or creation templates you need, then submit related changes together. Blueprints, materials, effects and levels share that workflow. An AI agent can keep the complete draft and query results on disk and bring only relevant entries into context.

**[Install the editor plugin and SDK](https://github.com/xianruiyang/UeAgentInterfacePak/blob/main/docs/INSTALL.md)** · [Complete source package](https://github.com/xianruiyang/UeAgentInterfacePak/releases/download/v2026.12.31/UAI-UE5.9.0-Win64-Source.zip)

## Token savings vs. the official UE 5.9 MCP

UAI used **32.24% fewer tokens** with a fresh agent and project for each task and **35.64% fewer** when one agent completed all eight in sequence.

[![Token counts for UAI and the official UE 5.9 MCP by task, including cached input. UAI used 32.24% fewer tokens across independent tasks and 35.64% fewer in sequence.](https://raw.githubusercontent.com/xianruiyang/UeAgentInterfacePak/main/docs/benchmarks/tokens.svg)](https://github.com/xianruiyang/UeAgentInterfacePak/blob/main/docs/benchmarks/README.md#costs)

**[Savings and demos by task →](https://github.com/xianruiyang/UeAgentInterfacePak/blob/main/docs/benchmarks/README.md#tasks)** · [Full-size chart](https://raw.githubusercontent.com/xianruiyang/UeAgentInterfacePak/main/docs/benchmarks/tokens.svg) · [Method](https://github.com/xianruiyang/UeAgentInterfacePak/blob/main/docs/benchmarks/README.md#method) · [Disclaimer](https://github.com/xianruiyang/UeAgentInterfacePak/blob/main/docs/benchmarks/README.md#disclaimer) · [Showcase](https://github.com/xianruiyang/UeAgentInterfacePak/blob/main/README.md#showcase)

[Doors](https://github.com/xianruiyang/UeAgentInterfacePak/blob/main/docs/benchmarks/prompts/01-door.md) · [Material](https://github.com/xianruiyang/UeAgentInterfacePak/blob/main/docs/benchmarks/prompts/02-material.md) · [UI](https://github.com/xianruiyang/UeAgentInterfacePak/blob/main/docs/benchmarks/prompts/03-ui.md) · [Niagara](https://github.com/xianruiyang/UeAgentInterfacePak/blob/main/docs/benchmarks/prompts/04-niagara.md) · [PCG](https://github.com/xianruiyang/UeAgentInterfacePak/blob/main/docs/benchmarks/prompts/05-pcg.md) · [Combat](https://github.com/xianruiyang/UeAgentInterfacePak/blob/main/docs/benchmarks/prompts/06-knight.md) · [Blockout](https://github.com/xianruiyang/UeAgentInterfacePak/blob/main/docs/benchmarks/prompts/07-whitebox.md) · [Enemy AI](https://github.com/xianruiyang/UeAgentInterfacePak/blob/main/docs/benchmarks/prompts/08-enemy.md)

This repository provides the **Python SDK and CLI 0.10.0**. Use `ueagentinterfacecmd` for a single request or `import uai` to reuse results and batch edits in a script.

## Play and inspect a level

Use [`client.pie`](docs/active/pie_flows.md) to run a background Play in Editor session. The agent can see the player’s view, hear the game when enabled and decide what to press next. For a scripted check, `session.run(steps)` can collect values without capturing pictures or sound.

[Watch the playtest](https://github.com/xianruiyang/UeAgentInterfacePak/blob/v2026.12.31/README.md#playtesting) · [Skeletal animation examples](https://github.com/xianruiyang/UeAgentInterfacePak/blob/v2026.12.31/README.md#animation) · [What changed in v2026.12.31](https://github.com/xianruiyang/UeAgentInterfacePak/blob/v2026.12.31/docs/releases/2026-12-31.md)

## Connect to UE 5.9.0

Start the [matching UAI 0.9.0 plugin](https://github.com/xianruiyang/UeAgentInterface/blob/v2026.12.31/README.md) in the editor. From this repository's root, run these commands with Python 3.10 or later. Substitute your project path.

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
- Already using a virtual environment? Install from this directory with `python -m pip install ".[authoring]"`. The [release page](https://github.com/xianruiyang/UeAgentInterfacePak/releases/tag/v2026.12.31) also provides a wheel. Install the `authoring` extra for HJSON and YAML support.

[Detailed SDK and CLI reference in Chinese](docs/PYTHON_SDK_AND_CLI.md) · [License](LICENSE)
