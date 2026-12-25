[English](README.md) · **简体中文**

# 可选的独立 CLI 打包

[常规 SDK 安装](../README.zh-CN.md)已提供 `ueagentinterfacecmd`。需要独立的 Windows 可执行文件时，在仓库根目录运行 `.\tools\build.ps1`。

脚本使用当前 Python 环境，缺少 PyInstaller 时会自动安装，输出 `dist/ueagentinterfacecmd.exe`。建议使用独立构建环境。运行时自动发现项目，也可传入 `--project` 或 `--connection`。[CLI 用法](../cli/README.zh-CN.md)
