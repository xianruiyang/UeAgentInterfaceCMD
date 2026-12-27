[English](README.md) · **简体中文**

# UAI Python SDK 与命令行工具 · 0.8.0

连接正在运行的 Unreal Editor，查询内容、编辑 HJSON 草稿并读回保存结果。单次查询可用 `ueagentinterfacecmd`，需要多步操作时用 `import uai` 编写脚本。

**[安装编辑器插件和 SDK](https://github.com/xianruiyang/UeAgentInterfacePak/blob/v2026.12.28/docs/INSTALL.zh-CN.md)** · [完整源码包](https://github.com/xianruiyang/UeAgentInterfacePak/releases/download/v2026.12.28/UAI-UE5.9.0-Win64-Source.zip) · [选择引擎版本](https://github.com/xianruiyang/UeAgentInterfacePak/blob/v2026.12.28/docs/UPGRADING.zh-CN.md)

本版增加了 `client.work()` 和 `uai.brief()`，可复用本地查询回执，按需查看详情。[查看八题 Token 对照与方法](https://github.com/xianruiyang/UeAgentInterfacePak/blob/v2026.12.28/docs/benchmarks/2026-12-28.zh-CN.md)

## 连接 UE 5.9.0

在编辑器中启动配套的 [UAI 0.7.0 插件](https://github.com/xianruiyang/UeAgentInterface/blob/v2026.12.28/README.zh-CN.md)。使用 Python 3.10 或更高版本，在本仓库根目录执行以下命令。把示例路径换成你的项目。

```powershell
python.exe .\tools\sdk_environment.py install
python.exe .\tools\sdk_environment.py status
python.exe .\tools\sdk_environment.py cli -- --project 'D:\Games\Demo\Demo.uproject' exec project.summary
```

`status` 应显示 `ready`。确认最后一条命令返回 `ok: true`。安装程序把依赖放在 `.venv-sdk` 内。在项目中新开终端后，可直接运行 `ueagentinterfacecmd exec project.summary`。

## 第一个脚本

把下面的内容保存为 `check.py`，运行 `python.exe .\tools\sdk_environment.py run -- check.py`。

```python
import uai

with uai.connect_project(r"D:\Games\Demo\Demo.uproject") as ue:
    summary = ue.project.summary().raise_for_error()
    print(summary.payload)
```

在项目内可省略参数，`uai.connect_project()` 会向上查找最近的项目。同一目录有多个项目时，传入具体的 `.uproject` 文件路径。

## 编辑资产

1. 使用 `ue.asset.open(at=path)` 打开已有资产。用 `ue.asset.find` 查找字段或查询能添加的内容。
2. 将命中结果交给 `doc = ue.draft(opened, hit)`。修改选中的内容，调用 `doc.save()` 保存到本地。此时 UE 资产尚未改变。
3. 用 `ue.asset.apply([opened])` 提交草稿。检查状态、问题列表和实际保存值，再继续后续操作。

## 减少重复查询

一次制作中可以给完整结果取名。下面的脚本只读取项目设置，把回执保存在项目的临时目录。

```python
import uai

with uai.connect_project() as ue:
    work = ue.work("tmp/my_task")
    result = ue.project.summary()
    work.check(result, save="settings")
    print(uai.brief(result))
```

继续处理同一份数据时可用 `work.read("settings")`。要确认编辑器当前状态，请重新查询。`work.addable` 可一次查找多个候选，保留同名选项和未命中项。

## 安装选项

- `install --with-animation` 同时安装 NumPy 和 SciPy。用 `status` 查看安装情况。
- `uninstall` 移除本次安装管理的环境和启动器。
- 已有虚拟环境时，在本目录执行 `python -m pip install ".[authoring]"`。也可下载[发行页](https://github.com/xianruiyang/UeAgentInterfacePak/releases/tag/v2026.12.28)的 wheel，安装时选择 `authoring` 以支持 HJSON 和 YAML。

[SDK 与 CLI 详细参考](docs/PYTHON_SDK_AND_CLI.md) · [许可证](LICENSE)
