[English](README.md) · **简体中文**

# SDK 工具

常规安装按[安装说明](../README.zh-CN.md)进行。以下命令从 SDK 根目录运行。

| `python.exe tools/sdk_environment.py` 后的参数 | 用途 |
| --- | --- |
| `install` | 安装 SDK 环境和用户命令。加 `--with-animation` 可安装 NumPy 和 SciPy。 |
| `status` | 查看解释器、启动器和依赖。 |
| `cli -- --project PATH exec project.summary` | 在托管环境中查询项目摘要。将 `PATH` 换为项目文件路径。 |
| `run -- script.py` | 在同一环境中运行 Python 脚本。 |
| `uninstall` | 移除本次安装管理的启动器和环境。 |

`uai_binding/generate_bindings.py` 从插件指令清单生成 Python 绑定。另见可选的[独立打包说明](../build/README.zh-CN.md)。
