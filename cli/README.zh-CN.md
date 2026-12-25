[English](README.md) · **简体中文**

# 在终端使用 UAI

[安装 SDK](../README.zh-CN.md) 后，在 UE 5.6.1 项目目录打开终端。下面三条命令依次查看本地参数结构、探测编辑器连接和读取项目摘要。

```powershell
ueagentinterfacecmd describe asset.find
ueagentinterfacecmd connection probe
ueagentinterfacecmd exec project.summary --format json
```

在项目外运行时，用 `ueagentinterfacecmd --project D:\Games\Demo\Demo.uproject exec project.summary` 指定项目。单独管理连接文件时，可用 `--connection` 代替 `--project`。

需要传参时，在 `--params-file`、`--params-stdin` 和 `--params-json` 中选一种。使用 UTF-8 JSON 文件可避开终端转义问题。默认输出为紧凑文本，程序读取用 `--format json`，保存完整响应使用 `--report result.json`。

`uai` Python 包与 `uai_cli` 命令共用同一个客户端。[SDK 示例](../README.zh-CN.md) · [详细参考](../docs/PYTHON_SDK_AND_CLI.md)
