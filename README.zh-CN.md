[English](README.md) · **简体中文**

# <img src="https://raw.githubusercontent.com/xianruiyang/UeAgentInterfacePak/main/docs/images/uai-mark.svg" alt="" width="42" height="42" align="middle"> UAI · HJSON 编辑 SDK 与命令行

从 UE 打开本地 HJSON 草稿，按需查找字段、节点和创建模板，再把一组修改交回编辑器。蓝图、材质、特效和关卡共用这套编辑流程。模型可以在本地保留整份草稿和查询结果，只把需要判断的部分放进上下文。

**[安装编辑器插件和 SDK](https://github.com/xianruiyang/UeAgentInterfacePak/blob/main/docs/INSTALL.zh-CN.md)** · [完整源码包](https://github.com/xianruiyang/UeAgentInterfacePak/releases/download/v2026.12.31/UAI-UE5.9.0-Win64-Source.zip)

## 与 UE 5.9 官方 MCP 相比，UAI 省了多少 Token？

每题使用新代理和独立工程时，UAI 合计少用 **32.24%** 的 Token。同一代理在同一工程连续完成八题时，合计少用 **35.64%**。

[![UAI 与 UE 5.9 官方 MCP 逐题 Token 用量，含缓存输入。独立八题少用 32.24%，连续八题少用 35.64%。](https://raw.githubusercontent.com/xianruiyang/UeAgentInterfacePak/main/docs/benchmarks/tokens.zh-CN.svg)](https://github.com/xianruiyang/UeAgentInterfacePak/blob/main/docs/benchmarks/README.zh-CN.md#costs)

**[逐题节省比例、素材与成品 →](https://github.com/xianruiyang/UeAgentInterfacePak/blob/main/docs/benchmarks/README.zh-CN.md#tasks)** · [查看大图](https://raw.githubusercontent.com/xianruiyang/UeAgentInterfacePak/main/docs/benchmarks/tokens.zh-CN.svg) · [测试方法](https://github.com/xianruiyang/UeAgentInterfacePak/blob/main/docs/benchmarks/README.zh-CN.md#method) · [免责声明](https://github.com/xianruiyang/UeAgentInterfacePak/blob/main/docs/benchmarks/README.zh-CN.md#disclaimer) · [作品展示](https://github.com/xianruiyang/UeAgentInterfacePak/blob/main/README.zh-CN.md#showcase)

[双开门](https://github.com/xianruiyang/UeAgentInterfacePak/blob/main/docs/benchmarks/prompts/01-door.zh-CN.md) · [太极材质](https://github.com/xianruiyang/UeAgentInterfacePak/blob/main/docs/benchmarks/prompts/02-material.zh-CN.md) · [技能树](https://github.com/xianruiyang/UeAgentInterfacePak/blob/main/docs/benchmarks/prompts/03-ui.zh-CN.md) · [Niagara](https://github.com/xianruiyang/UeAgentInterfacePak/blob/main/docs/benchmarks/prompts/04-niagara.zh-CN.md) · [PCG](https://github.com/xianruiyang/UeAgentInterfacePak/blob/main/docs/benchmarks/prompts/05-pcg.zh-CN.md) · [骑士连击](https://github.com/xianruiyang/UeAgentInterfacePak/blob/main/docs/benchmarks/prompts/06-knight.zh-CN.md) · [关卡白盒](https://github.com/xianruiyang/UeAgentInterfacePak/blob/main/docs/benchmarks/prompts/07-whitebox.zh-CN.md) · [远程敌人](https://github.com/xianruiyang/UeAgentInterfacePak/blob/main/docs/benchmarks/prompts/08-enemy.zh-CN.md)

本仓库提供 **Python SDK 和命令行工具 0.10.0**。单次查询可用 `ueagentinterfacecmd`，需要复用结果或批量修改时可用 `import uai`。

## 试玩与调试

通过 [`client.pie`](docs/active/pie_flows.md) 在后台启动编辑器内试玩。模型根据玩家画面和按需开启的游戏声决定下一步操作。只需检查运行值时，使用 `session.run(steps)` 即可，无需采集图像和声音。

[看裂谷学院试玩](https://github.com/xianruiyang/UeAgentInterfacePak/blob/v2026.12.31/README.zh-CN.md#playtesting) · [看骨骼动画](https://github.com/xianruiyang/UeAgentInterfacePak/blob/v2026.12.31/README.zh-CN.md#animation) · [v2026.12.31 更新说明](https://github.com/xianruiyang/UeAgentInterfacePak/blob/v2026.12.31/docs/releases/2026-12-31.zh-CN.md)

## 连接 UE 5.9.0

在编辑器中启动配套的 [UAI 0.9.0 插件](https://github.com/xianruiyang/UeAgentInterface/blob/v2026.12.31/README.zh-CN.md)。使用 Python 3.10 或更高版本，在本仓库根目录执行以下命令。把示例路径换成你的项目。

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
- 已有虚拟环境时，在本目录执行 `python -m pip install ".[authoring]"`。也可下载[发行页](https://github.com/xianruiyang/UeAgentInterfacePak/releases/tag/v2026.12.31)的 wheel，安装时选择 `authoring` 以支持 HJSON 和 YAML。

[SDK 与 CLI 详细参考](docs/PYTHON_SDK_AND_CLI.md) · [许可证](LICENSE)
