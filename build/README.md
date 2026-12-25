**English** · [简体中文](README.zh-CN.md)

# Optional standalone CLI build

The [standard SDK installation](../README.md) already provides `ueagentinterfacecmd`. Use `.\tools\build.ps1` from the repository root only when you need a standalone Windows executable.

The script uses the active Python environment, installs PyInstaller if missing and writes `dist/ueagentinterfacecmd.exe`. Run it in a dedicated build environment. The executable discovers the project at run time and accepts `--project` or `--connection`. [CLI usage](../cli/README.md)
