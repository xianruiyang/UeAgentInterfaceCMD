**English** · [简体中文](README.zh-CN.md)

# SDK tools

For a standard installation, use [the setup guide](../README.md). Run the following from the SDK root.

| Command after `python.exe tools/sdk_environment.py` | Purpose |
| --- | --- |
| `install` | Set up the managed SDK and user CLI. Add `--with-animation` for NumPy and SciPy. |
| `status` | Show the interpreter, launcher and dependencies. |
| `cli -- --project PATH exec project.summary` | Read the project summary. Replace `PATH` with a project file. |
| `run -- script.py` | Run a Python script in that environment. |
| `uninstall` | Remove this installation's launcher and environment. |

`uai_binding/generate_bindings.py` generates the Python bindings from the plugin manifest. [Standalone packaging](../build/README.md) is optional.
