# Python SDK 与 CLI

`UeAgentInterfaceCMD` 提供公开的 `uai` SDK 和薄 CLI。SDK 可以管理定位结果、按命中项打开本地 HJSON、编辑并保存草稿。草稿写盘后，UE 资产尚未改变。通过 `asset.apply` 提交时，C++ 插件负责解释资产字段、校验引用、调用 UE 并返回实际写入和读回结果。

从[安装与导入](#安装与导入)开始。查指令看[命令发现](#command-discovery)。需要完整工作区或导入外部文件时看[外部输入](active/t60_hjson_external_input_domain.md)。

结果中的 `warnings` 保留服务端观察诊断，普通结果、operation 结果及声明式精简结果均透传。
一致性警告不改变 `ok`，也不触发 `raise_for_error()`；输入错误和真实执行失败仍使用错误合同。
SDK/CLI 不把警告解释成重试、回滚或改写资产的指令。

当前版本只提供 HTTP Transport Adapter，但 Client、Protocol、静态 command
method 和 CLI 不依赖 HTTP 类型。以后增加 TCP、UDP 或其他 Transport 时，公开
command 调用方式不变。

## 安装与导入

在 CMD 源码目录外或项目根目录执行一次显式安装：

```text
python.exe UeAgentInterfaceCMD/tools/sdk_environment.py install
python.exe UeAgentInterfaceCMD/tools/sdk_environment.py status
```

该入口在 CMD 的 `.venv-sdk` 创建专用 Python 环境，editable 安装当前 SDK 和
`authoring` 可选依赖。HJSON 解析库用于编辑导出的文本，PyYAML 提供给项目中执行的 skill 校验工具。依赖在 `pyproject.toml` 声明。HJSON 的资产语义由服务端拥有。安装局限于专用 Python 环境。
同次安装把原生 `ueagentinterfacecmd` 入口放到用户 `~/.local/bin`，指向该独立环境；Windows 文件名带 `.exe`。
Windows 缺少该目录时补充用户 PATH，已有终端或宿主需重新打开以继承；其他系统按安装提示配置 shell PATH。
安装记录只用于识别本工具拥有的入口，不覆盖其他软件的同名文件。`status` 同时报告入口归属和 PATH 实际命中。
需要 NumPy 或 SciPy 的动画制作脚本可以启用 `animation` 可选依赖组，安装到同一个 `.venv-sdk`。

```text
python.exe UeAgentInterfaceCMD/tools/sdk_environment.py install --with-animation
```

`status` 验证 UAI、HJSON 和 PyYAML 可导入，并报告 PyYAML 版本及 NumPy、SciPy 的安装情况。动画脚本在同一个环境中导入 UAI 和数值库。
脚本再启动 Python 子进程时可用 `sys.executable` 复用该解释器。

首次安装需要可用包源；已准备 wheel 时可用 `install --no-index --find-links <wheel目录>`。
安装继承调用进程的 pip/代理配置，不自动绕过代理或关闭 TLS 校验。环境变量使用 SOCKS 代理时，
安装器经调用方 Python 的可用代理支持下载 PySocks wheel，再离线安装到专用环境；也可由 `--find-links` 提供该 wheel。
调用方也缺少代理支持时明确保留安装错误；已安装环境的日常运行不需要包源。
更新前暂存本工具自有环境和 CLI；依赖安装、导入校验或入口发布报错时恢复先前状态，首次失败移除半成品。
恢复遇到锁定文件等错误时，明确给出保留的备份目录，不删除尚需恢复的原安装。用户共享 PATH 项继续保留。

日常执行复用环境，不重新安装、不访问包源：

```text
ueagentinterfacecmd exec query.command.search --params-json '{"intent":"clone"}'
python.exe UeAgentInterfaceCMD/tools/sdk_environment.py run -- tmp/my-task/create.py
```

也可直接调用 `.venv-sdk/Scripts/python.exe`（Windows）或 `.venv-sdk/bin/python`。
`cli` 转交已安装的 CLI，`run` 原样传递 Python 参数；两者保留工作目录与退出码。
公开 `uai.connect_project()`、CLI 和项目 `project_uai_client()` 共用 CMD 的项目连接实现。
该环境的 editable 安装指向当前源码，所以普通 SDK 源码更新无需每轮重新安装。依赖声明变化时显式重跑 install。
环境缺失或安装失败时明确报错，不在普通调用中静默 pip 安装。

Windows 上，已加载项目 `.codex/config.toml` 并将 `VIRTUAL_ENV` 指向 `.venv-sdk` 的 Codex 会话，可以在项目根或子目录直接用 `py <script.py>` 执行制作和校验脚本。普通项目调用沿用该环境。遇到解释器选择疑问时，在脚本实际运行的目录用 `py -B -c 'import sys; print(sys.executable)'` 确认路径。未加载项目绑定的会话用上面的 `run` 入口。

不用时通过基础 Python 卸载，移除本次安装的用户 CLI 入口、安装记录和自有 `.venv-sdk`：

```text
python.exe UeAgentInterfaceCMD/tools/sdk_environment.py uninstall
```

卸载保留共用的用户 bin 目录与 PATH 项、其他安装接管或外部替换的同名入口，不删除源码、UE 内容、任务脚本或用户其他环境；不关闭 UE。已有自行管理的 Python
环境也可按标准 `pip install -e "./UeAgentInterfaceCMD[authoring]"` 安装，生命周期由调用方管理。

业务代码只导入一个包：

```python
import uai
```

`import uai` 不读取配置、不连接网络、不启动线程，也不触碰 Unreal Editor。

本地项目无需手工准备连接文件或凭据：

```python
with uai.connect_project() as client:
    result = client.editor.dirty_resources()
    result.raise_for_error()
```

省略项目时从当前目录向上查找最近的 `.uproject`；也可传项目目录或 `.uproject` 文件路径。
显式指定目录时只使用该目录；同一目录存在多个项目时须指定文件。可选 `io_timeout_seconds` 控制调用超时。
连接复用项目 UAI 配置。临时文件不含凭据，建立连接后立即清理并恢复环境。`connect_project()` 和 `connect()` 均返回 Client，推荐用 `with`。直接赋值时在 `finally` 里调用 `client.close()`。

### 在多个脚本间共用制作结果

同一客户端上可用 `w = c.work("tmp/my_task")`。这是本地组合，底层仍使用 `asset.find/open/apply`。没有新命令、远端会话、自动提交或写入重试。只在给出 `save` 时保存公开结果，不保存连接和运行句柄。无需保存时用 `c.work()`。

```python
o = w.open(package, "Blueprint", {"parent": parent_class}, save="bp")
rows = w.addable(o, ["nodes"], names, file="graphs/EventGraph.hjson", save="nodes")
print(uai.brief(rows))
if rows and all("entry" in r for r in rows):
    d = c.draft(o, rows[0])
    # 在同一个 d 中添加所需成员、填值并连线
    for row, key in zip(rows, keys, strict=True):
        d.add(row, key)
    d.save()
    saved = w.check(c.asset.apply([o]), "commit")
```

`w.open(package)` 打开已有资产，接受 `profile_id`，返回草稿目录字符串。新建时第二项和目录 `where.kind` 接受 UE 短类名、完整类路径、工厂显示名或 UE 提供的源名称。只使用完整且唯一的模板。传入空字典与省略可选输入效果相同，模板自身的输入和显式填写的零值、空值均保留。多候选时沿用查询返回的 `create` 和 `select`，勿猜测显示名。批量查询 `where.names` 在同一页共享创建菜单，精确命中优先，同名项保留。

`w.addable(o,key,names,file=...)` 逐页按原序返回成员候选行，单个字符串 key 表示一层。names 可混用名称和 `{"name":名称,"select":所选条件}`。同名时保留所选的 `into/entry` 模板，或把候选的名称和选择条件一起传回。普通名称查询可用带空格的菜单标题或去掉空格的拼写，忽略大小写。同一查询内，一个创建动作的多个原生名称只占一项。`uai.brief` 显示最接近输入的真实名称。一次批查若有多个输入指向同一位置、同一创建操作和相同模板内容，摘要会合并展示。合并时各行开头列出从零开始的原下标，`all` 表示整批。原始列表仍逐项按序返回。批量创建时将实例键列表和原始行用 `zip` 配对，交给 `d.add(row,实例键)`。不要把菜单名当作 `entry` 的键，同名项可能自动带数字后缀。原始行的 `query` 对应调用位置，`matched_name`（如有）仅用于显示。不同预设或不同对象继续分开。直接用 `d.add(row)` 或原样使用返回的 `create`，不从显示名反推写入值。`miss.options` 只供重新搜索，歧义项保留选择条件。路径、键和 `select` 仍使用实际返回值。选择已失效时该项返回 miss，同批其他项仍可用。模糊查使用 `c.asset.find(at=位置,want="addable",text=词,template=True)`。

蓝图组件优先用准确的菜单名。精确类名同时对应组件和资产预设时，自动选唯一无预设项。仍有歧义再从返回候选选择。

材质表达式解析到唯一的已加载类时，候选行的 `inputs` 和 `outputs` 给出 UE 初始化后的引脚名。连线使用返回的名称。提示在 `entry` 之外，`d.add` 不会据此写入默认连线。Custom 初始为 `custom_inputs: []`。改过动态引脚、函数依赖未展开或出现 `pin_preview_error` 时，先保存草稿再按节点查 `w.rules`。遇到不匹配的引脚，按该方向的 `choices` 修正。

`w.place(o, actors, file=...)` 用于向一个 Level 分片批量新增可摆放的 Actor。与 `w.addable(o,"actors",类名列表)` 共用插入地址。单层默认第一分片，多层时先查 `w.addable`，按 `miss.reason="select_owner"` 下的 `miss.choices[].at.file` 指定目标 `file`。手动新增时用 `d=c.draft(o,row)` 打开模板的目标文件。默认每个键是新实例名，已有对象可按下文选择更新模式。例子中的位置为世界厘米，旋转按 Pitch、Yaw、Roll 度数，缩放为倍率。每个可选字段独立，缺省不覆盖原生值。

```python
d = w.place(o, {"Fill": dict(type="PointLight", translation=[40, 0, 250],
                             properties={"Intensity": 1800, "LightColor": [255,218,165,255]})})
# 多个分片均已就绪后显式提交
print(uai.brief(w.check(c.asset.apply([o]))))
```

公共反射属性的数值元组推荐直接写数组。也接受 `{"components":[...]}` 和完整的 `{"fields":{"R":255,"G":218,"B":165,"A":255}}` 等同型命名结构。分量顺序按类型取 XYZ(W)、Pitch/Yaw/Roll 或 RGBA，FColor 取 0 到 255 的整数，FLinearColor 用线性值。命名结构必须齐全，不能混写。这一规则用于公共属性值，K2 引脚默认文本、材质参数及变换各自的外层协议仍按实际规则填写。

改已有对象用 `w.place(o, {"Lamp": {"properties":{"Intensity":2500}}, "Old":{"$delete":True}}, update=True)`。按本地键查当前地图的 actor_files，指定 file 只改该分片。沿用变换和属性写法，不填 type。未提交的新行沿用新增时的类和默认组件规则，同批按类查询一次。已导出的实例沿用实际字段和可编辑性。同名字段只在 UE 明确标注组件是否仅供编辑器使用时才按用途区分。普通写法优先匹配运行时对象，仍有多个时返回实际归属供选择。要指定辅助组件可直接写 `("组件名","字段名")`。先检查目标是否唯一，再保存变更文件，返回这些路径。后续保存失败会尝试按原字节恢复之前的文件，如有并发写入请重读冲突文件。省略键不删除。新建和修改都需要显式 `asset.apply`。

同一份声明需反复增改时用 `paths=w.place(o, actors, update="merge")`。已有键仅更新提供的字段，type 可省，提供时须匹配 UE 模板的实际类。缺失键需提供 type 才新增。省略保留，删除依然需要显式 `{"$delete":True}`。与 update=True 一样返回本次改动的本地路径列表，空列表只说明这次没有新改动。重开后用当前键，尤其留意读回中的 key_changes。同键跨分片或多层目标不确定时指定 file。

SDK 复用 `asset.find` 批查类模板。设置属性时每类先暂存一个真实声明，从该草稿的 Actor 和默认组件规则查字段及所属组。属性重名时用 `("组件名", "字段")` 或 `("", "字段")` 指定 Actor 本身。字段赋值沿用 HJSON 的 value 格式，数组、结构、对象路径不另作推断。只在本批内复用规则，返回已本地保存的 DraftDocument。查询或组稿失败会尝试恢复该分片原文，有并发修改时保留现场并提示重读合并。此调用不新建或切换地图，不提交 UE。复杂选项仍可用 `w.addable` 和 `d.add` 自行选模板。

提交后的 `readback` 若有 `key_changes`，在对应的 `file` 和集合路径 `key` 下用 `keys` 一次映射草稿键到保存后的键。修改标题等操作可能触发这种变化。

`w.check(result,save)` 返回成功的 payload。每次 `check/open/addable/rules/place` 会提示冲突、警告和未查范围，`w.notices` 保留本次各页的完整提示。成功打开仍可能有合并冲突。摘要按同类冲突给出数量、示例路径和原列表下标范围，用 `w.notices[0]["issues"]` 等提示位置查看三方值。失败保留原 ServerCommandError，从异常的 result 核对提交状态。命令成功但回执写盘失败时勿重放。运行句柄及产物仍取自原 Result。

具名回执是目录下的 `uai.<名>.json`。同目录新脚本用 `w.read("bp")["draft"]` 取路径，`w.read("nodes")` 取整组候选行。要另存分页提示可用 `w.save("notes", w.notices)`。同名替换。旧回执只记录当时状态。

若原生查询或编译器报告细分原因，`issues[].related` 保留去重后的相关对象名和具体消息。按 `at` 回到草稿，用这些信息定位需改的成员。原生对象名不一定是 HJSON 键。

`w.rules(o, key, file=..., text=..., source=..., all_pages=False, save=...)` 沿用 `w.addable` 的文件和键路径，单路径执行一次 `asset.find(want="rules")`。传多条路径如 `w.rules(o,[["nodes",a],["nodes",b]],file=f,save="dirs")` 时，SDK 按序逐路径查询，返回同序列表，全部成功后写成一份回执。传 `[]` 仍然表示根。用 `uai.brief(rows)` 合看，字段目录按名称定位。

当 `rule.properties` 给出分组的字段值而没有字段目录时，SDK 由本次结果补 `rule.fields[组]` 字段名列表，不另发请求。已有目录和原始字段不变，`uai.brief` 不重复列出同一目录。单项取 `rule`，集合按 `items` 读取，保留未查范围与 `next_page`。需要完整列表时可传 `all_pages=True`，沿同一查询的 `next_page` 逐页汇总原顺序的 `items`，多页额外字段按页保留在 `page_info`，有任意预览页则顶层也带 `preview=true`，单项与单页结构不变。按页取或复杂条件直接用 `asset.find`。新增内容在本地保存后再查动态字段。`uai.brief(q)` 对 `q=w.rules(...)` 的属性组列出字段和标量。结构体和已知内联对象仅展开下一层字段名，其余长串和非空复合值只列类型、长度。取具体值用 `q["rule"]["properties"][组][字段]["value"]`，无需重复查询。模块输入列表可先筛选再摘要。输入按可见性、可编辑性和来源分组，枚举显示 UE 键与含义。按实际 name 和候选键取值，不按摘要顺序写入。填值、比较或确认生效时读原值、编辑条件与来源，摘要不作为回填模板。

### 直接读改已定位的 HJSON

已安装 `authoring` 依赖的本地 SDK 可用 `client.draft(opened, hit)` 接收一项查询结果、它的 `at`、新增模板的 `into` 或草稿内文件名。文件名也可写成 `file=...`，与 `client.draft_file` 一致。省略第二项时，传 `opened` 则读取该次打开的文件与选中位置，传草稿目录则读资产入口。与 `client.draft_file` 共用项目及路径校验。这里不发 UE 请求，不解析资产含义，也不会自动提交。

预览也沿用相同入口。`c.draft(opened, preview="view")` 从 `asset.open` 的 `preview` 索引选择分组，`c.draft_file` 接受相同参数。单目标省略 `target`，多目标指定 `target="实际名称"`。可用 `c.draft(opened, opened.payload["preview"]).root` 查看目标与组。分组路径相对索引，SDK 不猜资产目录。按需打开预览窗口，修改各组并分别 `save()`，最后一次 `c.asset.apply([opened],scope="preview")`，不会提交内容草稿。

跨脚本可沿用上一段拿到的目录 `directory`。目录接受字符串或 `Path`，可用绝对路径或相对于连接项目的 `tmp/uai-drafts/…`。`client.draft(directory)`、`client.asset.find(at=directory)`、`client.asset.open(at=directory)`、`client.asset.apply([directory])` 的目录基准一致。第二项文件名和地址的 `file` 仍相对于草稿目录。旧草稿没有入口记录时，显式传入文件名或重新 `asset.open` 一次。目录提交仍包含该草稿的全部改动，支持单文件提交的资产可传 `[doc.path]`。

```python
with uai.connect_project() as c:
    opened = c.asset.open(at=asset).raise_for_error()
    matches = c.asset.find(at=opened, text=name).raise_for_error().payload
    [hit] = matches["items"]  # 已确认范围内唯一且没有下一页
    doc = c.draft(opened, hit)
    assert doc.value["value"] == old
    doc.value["value"] = new
    doc.save()
    saved = c.asset.apply([opened]).raise_for_error().payload
    print(saved["status"], saved.get("warnings"), saved.get("readback"))
```

`doc.path` 指向真实文件，`doc.key` 是逐级键和数组下标，带点号的名字仍是单个键。`doc.value` 指向选中处，`doc.root` 是同一个文件的根。修改同一文件内的多处值应共用一个对象。只在需要编辑已有文件时使用此方法。候选声明的新文件用 `draft_file` 取得路径，写入返回的 `document`，再按实际键编辑。

`doc.matches("名称一", "名称二")` 在已打开的当前文件中按键名或字符串值做不区分大小写的字面子串查询，键名还可忽略空格，返回 `[(键路径, 叶值), ...]`。任一词命中即可，容器键命中时包含其下叶值。可在同一次调用对照多处关联值。结果会反映尚未写回的本地编辑，不解析 UE 关系，也不跨文件或触发 UE 请求。跨文件定位、原生语义或未导出成员仍用 `asset.find`。

`save()` 仅写 HJSON，无差异返回 False。列表和元组都写成数组，读回为列表，不必舍入。改已有标量或等长数组元素时保留其他原文、注释、BOM 和换行，增加对象字段时只插入新成员。移除字典键、改变数组长度或替换类型可能重写该容器内部的格式和注释，需要逐字保留时用 `draft_file`。省略字段、显式删除和继承按服务端契约区分。重复键、所选位置不存在或写前发现文件已经变化时，先读回原文/最新草稿再合并，SDK 不代选、不覆盖已检测到的外部改动。保存后从 UE 返回的原生读回和重新打开的草稿核对结果，改名、移图或分片变化后应重新定位。

使用已消歧的字典型新增模板时，`doc=c.draft(opened, row)` 绑定目标文件。
`body=doc.add(row, key)` 按返回的 `into` 定位容器并深拷贝单个 `entry`，返回可继续编辑的新对象。 若模板指向新对象下尚未写出的可选映射，添加首项时自动创建该映射。上层对象和目标文件必须存在。
省略 `key` 时保留建议键。已有键用原对象编辑，新增时给出不同键。复用另一资产的模板时，先用
`doc=c.draft(目标, row["into"]["file"])` 明确目标。add 只在本文件按相同容器键展开，模板来源不能
重定向写入。目标图的候选资格、上下文引用及引脚仍由目标资产决定。一个文件的多行只需一个 doc，
不隐式写盘、提交或查询。数组、多键模板及其他格式直接按原有领域格式编辑。

- 分组属性可传 `properties={"组":{"字段":值}}`，只填指定的 `value`。不用这个参数表示 settings、槽位或非分组字段。
- 字面引脚用 `values={"输入名":值}`。模板明确标有 `struct<Vector2D>` 或 `struct<Vector>` 时，`d.add` 把对应的数值对或三元组写成 UE 所需的 `"(X=1,Y=2)"` 或 `"1,2,3"`。已知二维向量也可传 `"1,2"`。SDK 保留未知类型的原值。K2 数值结构可传数组或完整具名对象，如 `[1,2,3]`、`{"R":1,"G":0.08,"B":0.02,"A":1}`。`wildcard` 可同批连接上游并给另一输入赋值，插件按 UE 连线确定的实际类型转换。直接改 `inputs.<引脚>.value` 用法相同，重开读到 UE 的文本格式。蓝图和材质统一用 `links={"输入名":("源节点键","输出名")}`。
  材质只接受单来源，导出仍用单对象 `from:{node,pin}`，也可继续用 `single_links`。新增键在重开后可能变成原生语义键。

### 编辑 Input Action 草稿

从目录选择正确的工厂，按候选的 `needs` 补足新资产需要的输入。以下示例假定只有一个匹配工厂。多个候选时先按工厂、父类或目标上下文消歧。调用 `open` 得到本机草稿，允许先修改需要的属性，也可以提交默认草稿。

```python
import uai

with uai.connect_project() as client:
    found = client.asset.find(at={"folder": "/Game/Input"}, want="addable",
                              text="Input Action").raise_for_error()
    [factory] = [it["create"] for it in found.payload["items"] if "create" in it]
    opened = client.asset.open(at="/Game/Input/IA_Jump", create=factory).raise_for_error()
    saved = client.asset.apply(drafts=[opened]).raise_for_error()
    print(saved.payload["status"], saved.payload.get("issues", []))
```

本地配套 SDK 在已有的 `at` 和 `drafts` 参数中接受成功的打开回执或其 payload。需要单独预检时用 `client.asset.apply([opened], mode="check")`。已发行的旧 SDK 和 CLI 继续用 `draft = opened.payload["draft"]` 指向同一目录，CLI 直接传入实际路径和返回的地址。

`at=opened` 查询整个草稿，`at=hit` 复用命中位置。指定分片时传 `at={"root": opened, "file": file, "key": keys}`。在 `asset.find` 中指定 key 并省略 file 时，打开回执或其 payload 沿用回执中的文件，草稿目录或资产包名则优先使用提供方对顶层集合声明的唯一文件，例如材质的 `nodes` 在图文件、蓝图的 `components` 在组件文件。未声明唯一归属时沿用入口查询，蓝图节点等多图位置先选图。空数组选择文件根。显式 file 优先，编辑用返回的 `at` 或 `into`。同包多份草稿按返回的目录消歧。提交的 `drafts=[opened]` 仍以目录为单位。

实际写入后逐包查 `saved.payload.get("readback", [])`。蓝图、Control Rig、材质和 Niagara 提供 `row["result"].get("compile_status")`。`up_to_date` 与 `up_to_date_with_warnings` 分别表示受检范围通过、通过但有警告。缺字段、继承、无独立编译状态、仅检查和未改动都不能当作编译通过。使用 `scope="both"` 时先取 `payload["content"]`。

已有图可直接检查 `row.get("graphs", {}).get(hit["at"]["file"])`。回执只覆盖被抽取的修改地址所在图。`nodes`、`links` 为保存后的节点和输入连线数量，`same_ids` 对比打开时与提交后整张图的节点键和原生 GUID。标识覆盖不完整时省略 `same_ids`。连线数量相等仍需检查端点，按需用再次打开的 `doc.root` 与预期整图比较。

CLI 使用同一组参数。例如 `ueagentinterfacecmd exec asset.find --params-json '{"at":{"folder":"/Game/Input"},"want":"addable","text":"Input Action"}'`。填写枚举时可对所在字段查 `want="rules"`；向空数组增加触发器时查 `want="addable", template=True`，将返回的 `entry` 加到 `into` 所指的数组。发生错误时按 `issues[].at.file` 和 `issues[].at.key` 找到原处。

再次打开已有 Input Action 草稿时，`asset.open(at=opened)` 或 `asset.open(at=draft)` 会保留尚未提交的修改，并纳入 UE 已保存的其他字段。两个编辑者更改了同一个值时，`issues` 给出 `opened`、`current`、`desired` 和该值的地址。确认使用草稿值后，在 `asset.apply` 的 `resolve` 数组传入带该 `at`、`current` 的项。UE 现值再次变化时需要重新确认。

提交已经保存原生资产、但本地草稿尚未刷新时，结果包含 `draft_refresh_pending`。解除文件占用后对同一目录执行 `asset.open` 即可恢复发布。`asset.find` 和 `apply(mode="check")` 保持只读。缺失基线的 Input Action 草稿会保留原文件，`open` 可给出另一份当前原生资产的草稿位置供比较。

当字段受条件、继承或覆盖控制时，查该字段的 `want="rules"`，结合 `condition`、`depends_on` 和当前 `enabled` 判断。修改多个关联字段时可将需要的开关和值一并提交。按需读取回执中的 `effects`。其中 `state="expected"` 是预检，`state="saved"` 表明值已写入。若 `enabled=false`，查看 `effective_source` 或按该条目的 `at` 查询 `source="ue"`，确认实际使用的来源。没有 `effects` 时不推断所有字段都已启用。再次打开旧草稿遇到字段消失、类型或单位冲突时，先按定位保留并核对原改动，再选择当前字段。

### 创建资产、添加成员和读取原生字段

同一插入位置查多个候选，直接用现有的 `asset.find`。例如已知目标图和需要的候选名时，可在一个脚本中解析整组并保留结构化结果。

```python
pos = {"root": opened, "file": graph_file, "key": ["nodes"]}
query = {"names": names}  # 字符串，或 {"name": name, "select": choice}
page = 1
while page:
    reply = client.asset.find(at=pos, want="addable", where=query, page=page).raise_for_error().payload
    print(uai.brief(reply))
    # 在脚本里使用 reply["items"] 的原始 entry、into 或 create。
    page = reply.get("next_page")
```

`where.names` 独用，默认提供模板，不与顶层 text、select 或其他过滤混用。结果按请求顺序，每页最多 32 项。同一页蓝图节点的模板键互不重名，其他页或不同请求合入前仍需核对。目录里的 `create` 和成员的 `entry` 沿用单项格式。`choose` 要按实际语义选择，`options` 和 `miss.options` 是建议。需要模糊搜索时用 text。结果里的菜单建议不会自动写入。

批量名称查询在结果完整时优先匹配模板的真实候选名，保留同名项。返回项中先比对原名，再比对省去空格的展示名。蓝图可按 `Get 属性名`、`Set 属性名`、`事件名 (实例名)` 或 `函数名 (所属类)` 精确查找当前上下文中的项。保留 `entry` 内的限定信息，仍有多个候选时从 `choose` 选择。控件可用返回的 `candidate` 或调色板里确切的类名。新控件默认取最终键作实例名，显式 `name` 优先。`uai.brief` 将可区分的选项以短名显示，仍用实际返回模板写入。

蓝图、控件蓝图和动画蓝图的事件图可从本地草稿新增节点的 `["nodes",节点键,"outputs",输出名]` 查询 `want="addable"`。控件蓝图也支持本次新增的成员和点击等绑定事件，控件树与图表可同批提交。先 `d.save()` 即可，查询只预检同一份草稿。返回模板保留 `candidate_context`，连线仍使用 `links` 或目标输入的 `from`。背景菜单容忍未完成的连线，从具体引脚查询时图须能通过预检。

`uai.brief(d)` 接受 `c.draft` 返回的草稿，列出所选层前 12 项、子项数量和最多 8 个子键。长字符串和未列完的键标明省略，按需再查 `d.value` 或 `d.matches`。

`uai.brief(result)` 或 `uai.brief(result.payload)` 只在本地生成显示文本，不调用编辑器，不修改原始结果。可直接传 Result 以保留命令错误与诊断。用 `uai.brief({"scene": result, "layout": d})` 可按标签合看多份 Result、DraftDocument 或规则回执，独立结果分别核对。批量模板按查询顺序展示名称、引脚、选择、未解决项与分页信息。输入后的 `*` 表示必须接线。模块输入混合列出时，不可见或不可编辑的纯模板按状态、条件列出原名。新增候选和模块输入规则都可用 `uai.brief(row)` 单独显示。输入规则按与列表相同的逻辑区分模板和读回值，不会把字段模板当作新增对象。实际存值、生效值与诊断仍展开。保存摘要省略 `observed` 抽样，检查实际值时读取完整 `readback` 或重开草稿。不要把摘要当成写入数据。

[PIE 游玩与录制](active/pie_flows.md) 用 `s=c.pie.start("visit",snapshot="player",audio=True)` 后 `s.play(view=项目相对PNG路径)` 看画面。按需用 `s.part` 组合输入并以 MP4 复看，静音会话省略 audio。观察已有机位用 `s.cameras()`，调试运行时对象用 `s.run` 和 `s.ref`。

PIE 截图摘要保留可选音轨 `audio_index`、总览 `overview_index`、成功帧组的首图 `first_frame_index` 和记录到的一致原始尺寸 `size`。连续多组成功截图可合列显示，`common` 是共有字段，`capture_collection` 列出各行的列名。失败帧、漏帧和诊断单列。按 `result.payload["results"]` 各组 `overview.artifact_index` 和 `frames` 各帧的 `artifact_index` 取 `result.artifacts[i]`，不要把总览当原帧或假定索引连续。

蓝图节点行的 `inputs`、`outputs` 描述模板上的引脚。自身成员用 `Get 成员名 (Self)` 查，核对输出名和类型。无后缀的同名项可能是其他对象的函数。出现在 `connect` 的输入须按接线规则赋值。`pins: inspect_after_creation` 提示依赖实际节点。按引脚拖出的候选使用当前图与连线，背景菜单支持在节点尚未填全时查询。失败优先核对 `payload.issues`，其中 `related` 在可判定时提示同图后续独立节点的选择、近似名或误写字面值的引脚。它不预测未创建节点的动态类型，也不替代提交时的原生校验。

PCG 新节点合入 `graph.hjson` 并 `d.save()` 后，在 `["nodes",节点键]` 查询 `want="rules"`。返回 `rule.fields` 和常规引脚的名称、类型映射 `rule.inputs`、`rule.outputs`。追加方向键查含高级口的完整映射，追加引脚名查类型、是否必填和是否允许多连。引脚按当前草稿的设置预览，无需先提交节点。设置字段自身的规则可单独查询。材质图和材质函数仍以 `x`、`y` 读回布局，新增或移动也可写 `position: [x, y]`。

Niagara 的渲染器以 `["emitters",实例名,"renderers",键]` 定位，独立发射器从 `renderers` 开始。在该行的 `properties` 下用 `w.rules` 查 `rule.fields`，按 UE 公开的可编辑直接对象引用设置 `properties.<组>.<字段>.value`。已有和新增渲染器用同一格式，新增保留菜单的 type。材质使用与渲染器兼容的对象路径。读取 `source="ue"` 核对已保存的属性，运行中还可能有参数覆盖材质。要改变粒子属性来源则查询 `bindings`，改 `bindings.<名>.from`。两种修改可在同次提交。

Niagara 的阶段模块列表同样接受 `where.names`。在 `["stages",阶段键,"modules"]` 查询 `addable`，限定到该原生阶段可创建的脚本。用 `d.add(row)` 直接添加，必要时设置返回体的 `index` 和 `inputs`。同名脚本按 `choose` 的 `script` 消歧。对输入集合查询 `want="rules",source="ue"`，逐项核对来源、实际生效值和编辑条件，留意 `next_page`。单项查询保留完整绑定选项。`uai.brief` 汇总规则、原生诊断覆盖和提交状态，合并重复报错，完整的说明、绑定列表和诊断均在原回执中。可在 `content_graph.diagnostics` 里区分已观察、未覆盖和不适用的来源。

用已有骨骼限位定义新建单角色动作时，使用带动画依赖的[逐骨制作短路径](active/t22_sequence_domain.md#single-binding-motion)。`from uai import motion` 可一次读取参考帧，编写逐骨目标，保存、重开、检查穿插并录制多机位。需要新建定义、编辑复杂序列或恢复异步事务时见[逐骨制作 SDK 示例](active/t22_sequence_domain.md#native-bone-authoring-through-the-sdk)。

蓝图、Widget Blueprint、材质实例、AI 资产、PCG 图、音频图、Texture Graph、Level Sequence、Blend Space、Optimus 图和 Mesh Deformer Collection 均按目标目录的候选创建。蓝图在 `create.inputs.parent` 选择父类，材质实例在同名键选择父材质，Blend Space 选择维度对应的工厂并填写 `inputs.skeleton`，Optimus 填写 `inputs.skeletal_mesh`。StateTree 选择 `inputs.schema`；原 AI 创建入口的默认类为 `/Script/GameplayStateTreeModule.StateTreeAIComponentSchema`。Sequence 的轨道、范围与绑定，Blend Space 的轴与采样点都可在首次提交前写入草稿。

在蓝图草稿根、成员集合、图、引脚或父组件的位置查询 `client.asset.find(at=position, want="addable", text=label, template=True)`。将选中的 `entry` 加入 `into` 所指的集合。新函数使用返回的 `document` 建图，入口由 UE 生成。返回 `choose` 时用其中一项作 `select` 继续查询。从已有 Niagara 资产复制模板并编译时，用 `client.niagara.asset_duplicate(source_ref, target_ref)`。草稿菜单还未接管的包构造器可通过 `client.asset.factory_candidates("asset.object.create")` 查询，选中后交给 `client.asset.object_create`。

IK Rig 和 IK Retargeter 也使用目录候选和 `asset.open`。在首次提交前，IK Rig 的 `rig.hjson` 可填写 `preview_mesh`，IK Retargeter 可填写 `rigs.source` 和 `rigs.target`。从骨架导入 Control Rig 的骨层级、直接创建空默认网格的形状库、创建动画层接口，各有独立原生入口。[动画 Rig 创建与公开 SDK](active/t57_animation_rig_command_migration.md)

可编辑字段、关系与位置从 `asset.find` 读取。独立观察 UE 图结构、引脚接口、继承属性或指定字段的存在状态，使用 `client.content_graph.compound`。单节选择 `summary`、`structure`、`items`、`relations` 或 `properties`，在 `options` 中填写该节原生筛选条件。匹配条目按节返回，选中范围没有条目时该节可省略。

```python
observation = client.content_graph.compound(
    target,
    input={"section": "properties", "options": {
        "containers": [graph], "owners": [owner], "fields": [field],
        "include_presence": True,
    }},
)
observation.raise_for_error()
rows = observation.payload["sections"].get("properties", [])
```

一次读多节时沿用 `input={"sections": ["summary", "structure"]}`。原生编译状态和告警使用 `content_graph.diagnostics`；磁盘包依赖使用 `asset.relations`。

### 打开关卡及读取字段

将现有地图的包路径传给 `client.asset.open(at=map_path)`。返回的 `level.hjson` 按原生关卡列出 Actor 文件，每个文件按 Actor 名称组织组件、挂接、变换和属性。读取需切换地图时，操作结束后恢复原来的编辑世界。

做关卡摆放时，可用 `client.asset.open(at=map_path, profile_id="scene_editing")` 打开单独的精简草稿。它保留成员、挂接、变换、网格与材质覆盖、原生灯光亮度、颜色和衰减半径，以及 PostProcessVolume 的完整 Settings。碰撞、物理、其他灯光参数、PCG 和建模配方使用默认完整草稿。两种草稿可同时存在。查找、重开、重面检测和提交传所选的 `draft`，无需再次指定模式；省略的属性保留 UE 中的值。

连续操作时可直接从查询得到本地文件。下面假设已有地图和唯一匹配的 Actor。文件名可能来自分组内的另一个 Actor，选中对象的位置以 `key` 为准。批改时遍历所属层的 `actor_files`。从字典省略成员不会发出删除请求，重开也可能继续看到删减过的本地草稿。SDK 保存时会提示本地省略的对象行。明确移除 Actor 时写 `d.root["actors"][key] = {"$delete":True}`，再保存并提交。

```python
with uai.connect_project() as client:
    opened = client.asset.open(at=map_path, profile_id="scene_editing").raise_for_error()
    found = client.asset.find(at=opened, want="existing", text=actor_label,
                              where={"kind": "actor"}).raise_for_error()
    [hit] = found.payload["items"]
    path = client.draft_file(opened, hit)
    print(path, hit["at"]["key"])
```

`client.draft_file(opened)` 取入口文件，第二个参数可以是单个带 `at` 的命中、带 `into` 的模板、相对文件名或同一草稿内的绝对文件名。新增模板的目标文件可能还待创建。多项命中时先看父级、图、组件和关系。文件定位依赖本地连接项目及所选草稿，跨项目、跨草稿和越界路径会给出 `draft_location_invalid`。查该命中的子项时可直接传 `at=hit`。已有明确业务位置时保留完整 `root/file/key`。

在某个组件的属性行调用 `client.asset.find(at={"root": draft, "file": actor_file, "key": ["actors", actor, "components", component, "properties", category, field]}, want="rules")` 可读当前位置的值与填写规则。`source="ue"` 从实际对象读取，`source="draft"` 从选定草稿读取。对引用值或挂接父级使用 `want="relations"`，返回位置可继续查询。

增加 Actor 时在目标分片的 `["actors"]` 查 `want="addable", text=类名, template=True`。[唯一匹配的条目](active/t26_level_world_domain.md#actor-creation-and-component-scope)已含原生类或蓝图生成类的路径。标签和所属关卡默认取实例键与分片。修改 `state.label` 可保留身份改名，`state.attachment.parent.at` 填父 Actor 的 `{file,key}` 可修改挂接。组件以原生名称为键。明确删除用 `{"$delete": true}`。

保存草稿后可用 `client.asset.apply([draft], mode="check")` 预检，用 `client.asset.apply([draft])` 提交。重开核实实际状态和联动修改。独立草稿各自保留未提交内容。

可建模实体的组件在 `geometry` 中记录几何计数、修订和可编辑配方。编辑 `geometry.recipe` 后，提交会重新计算原生几何。烘焙网格另用 `mesh.modeling_session("create_static_mesh_asset", ...)`；要令组件使用烘焙结果，再改其网格引用。建模读取的位置与草稿冲突时，错误中会返回打开值、草稿值和 UE 现值，调用者可显式指定输入依据。

同一 SDK 客户端用 `world_context` 创建空地图或切换已有地图后，可以立即打开目标地图。首次依赖该地图的调用会等待完成并释放，切换失败时返回原错误。单独发起切换后不再读取时用 `result.operation.finish()` 收尾。CLI 对这两种一次性操作直接返回终态。查询可放置类型时，`client.world.actor_candidates` 可直接用保存后的地图包名。

在当前地图上，`client.world.scene_context(input={"workspace_root": draft, "surface_overlap": "exists"}).raise_for_error()` 直接返回包含 `payload["analysis"]["surface_overlap"]` 的业务结果。需要显式观察或取消时可用 `execute_exact` 获取原始响应。网格重导用 `surface_overlap` 检查既有摆放。命中可提前返回 `present`，`absent_in_examined_source` 只覆盖响应记录的区域与来源。

分区地图的 `level.hjson` 在 `state.data_layers` 下按 Data Layer Asset 对象路径保存 `initially_visible` 和 Runtime Data Layer 的 `initial_runtime_state`。用 `world.partition` 读 Actor 描述符当前的 `loaded` 与 `spatially_loaded`，用 `world.data_layers` 观察当前 Editor 可见性。临时切换可见性使用可关闭的 `data-layer-editor-state` 会话。HLOD 的计划与生成各有独立的 World Build 操作。

### 单资产预览

`w.preview(完整对象路径, timeout=45)` 将原生 `asset_editor`、预览索引和 `uai.video.capture` 放进同一个 `managed` 会话。只录现有画面时省略 `apply`。下面的字段以支持该配置的材质预览为例。

```python
with c.work().preview(object_path) as v:
    v.apply(subject={"Shape": "Plane"},
            view={"OrbitCamera": False, "Location": [150, 0, 0], "Rotation": [0, 180, 0]},
            capture={"FrameCount": 36, "IntervalSeconds": 0.05})
    movie = v.capture("tmp/angled.mp4")
print(v.closed["cleanup_complete"])
```

`v.apply(target=..., 组名={字段:值})` 在窗口就绪后重新打开草稿，沿用 `c.draft(...,preview=...)` 定位。单个 `literal/selected/components/path` 按已有结构填值，其他复合值传完整字典。先解析整组，再本地保存，最后将当前草稿的整个预览范围提交一次，返回该次公开 payload。已有预览改动也属于这个范围，内容草稿不会一起提交。设置按引擎原有作用范围生效，关闭不会复原设置。`v.capture` 只采集，使用新路径并沿用原录制选项。

离开 `with` 时关闭本次持有的会话并检查清理回执。用户已有窗口只借用，核对 `c.editor.open_assets()`。发生中断时检查 `v.handle.recovery_name` 和 `c.operation.pending()`，按实际状态恢复，勿重复打开。需要手动控制、接管或运行原生动作时仍可直接使用 `c.editor.session`。

从本地 MP4 复核所有显示帧可用 `r=uai.video.review(movie,"tmp/grid.png")`。`r["pages"]` 和 `r["times"]` 分别给出分图路径和影片秒。用 `uai.video.review(movie,on_frame=show)` 将影片时间和 JPEG 字节交给本地显示端，按时间播放。测量原尺寸像素用 `on_rgb`。详见[视频操作](active/t44_capture_media_operation.md#local-mp4-and-comparison)。

### 截图与临时取景

```python
shot = uai.video.capture(c, "tmp/view.png", view={
    "location_cm": [-600, 200, 360], "look_at_cm": [0, 0, 120], "fov_degrees": 65,
}, parameters={"render_width": 960, "render_height": 540})
print(shot["path"], shot["size"])
```

使用项目相对的新路径。PNG 返回实际路径、尺寸和采集信息。已恢复的单帧资产预览仅在打印时收起配置，`shot["capture"]` 和 JSON 保留完整结果。警告、失败或恢复异常按原样展示。MP4 沿用序列参数。省略 `view` 沿用当前画面。关卡临时机位使用 `viewport.instance.list` 的 `capture_active` 视口，自动保存、设置和恢复状态。可用 `rotation_degrees=[pitch,yaw,roll]` 替代看向点，按需给 `game_view`、`view_mode`。详细状态、完整回执和手动恢复见[视口控制](active/t45_viewport_graph_control.md)。

## 独立部署的 Connection TOML

显式连接独立部署时使用 `uai.connect("connection.toml")` 或 CLI `--connection`；
本地项目沿用上面的托管入口，不搜索或复用其他任务的连接文件。
一份 TOML 包含一次连接所需的全部网络配置。当前 C++ public command ingress
使用 `/api/uai/command`：

```toml
format_version = 1

[connection]
transport = "http"
endpoint = "http://127.0.0.1:17777"

[protocol]
version = "current"

[timeouts]
connect_seconds = 5.0
io_seconds = 120.0

[authentication]
mode = "bearer_env"
bearer_env = "UAI_AUTH_TOKEN"

[transport_options.http]
tls_verify = true
route_path = "/api/uai/command"
probe_path = "/api/ping"
auth_header = "X-UeAgentInterface-Token"
```

连接文件采用严格字段校验。当前 command ingress 强制认证，正式模板通过
`UAI_AUTH_TOKEN` 环境变量显式引用 secret；TOML、业务调用、command params、日志和
manifest 都不保存 token。也可以使用 `bearer_file` 引用只含 token 的受控文件。
`connection probe` 只证明与 command route 同属一个 owned transport 生命周期的
ping route 可达；probe 不进入 CommandService，也不证明 command 认证。只有真实
command Result 才证明认证后的 public command edge 可用。

并发 command 由服务端公共入口接收并排队，在 GameThread 上顺序执行；一个较慢的
command 不阻塞网络接入或 ping。等待队列已满时返回 `transport_backpressured`，
并明确说明该请求尚未执行。SDK 保留具体原因，不自动重试或重放。入口发现客户端断开时，
仍在排队的请求会跳过；已经开始执行的请求可能继续完成，断连本身不能证明操作失败。

## SDK 调用

本地项目使用托管连接，命名方法只发送一条对应的真实 command：

```python
import uai

with uai.connect_project() as ue:
    result = ue.query.command_search("editor runtime inspect")

if not result.ok:
    print(result.error)
else:
    print(result.payload)
```

只需确认连接时，在 `with` 内调用 `ue.probe()`。`connection_state` 表示客户端本地状态。查当前地图用 `ue.world.summary()`，切换地图用 `ue.editor.session` 的关卡策略。完整的已登记同义词优先于分散词命中，搜索不执行操作。查用法时从 `result.payload["commands"]` 原样选名，保留点号和下划线。`execute` 使用完整指令名，例如 `query.command.search`，参数键为 `intent`。误传方法名时，唯一匹配的诊断只提供建议，不会代为执行。

下列命名方法由 C++ 正式 manifest 生成。

```python
ue.query.command_search(intent)

ue.query.command_usage(commands)

# 复杂合同由生成 SDK 方法提供

ue.editor.open_assets()

ue.asset.find(at={"folder": "/Game/Media"}, want="addable", text="File Media", template=True)

ue.reference.origin_resolve(
    input={"target": {"source": "ue_object", "full_name": object_path}},
)

ue.project.summary()

ue.query.content_search(
    content_kinds=["actor", "component"],
    terms=["door"],
)

ue.content_graph.compound(
    target,
    input={
        "sections": [
            "summary",
            "structure",
            "items",
            "relations",
            "properties",
            "parameters",
            "diagnostics",
        ],
        "include_closure": True,
    },
    context={...},
    projection={...},
)

```

### 项目设置、外部来源和旧工作区

资产草稿使用前文的 `asset.find/open/apply`。项目设置和显式来源导入保留各自的路径与持久端。已经建立的 `content_graph` 工作区可以继续打开、导入和恢复，SDK 仍提供工作区句柄。底层导出和导入命令标为 `dormant`，普通命令搜索不会列出。需要核对历史命令及其接替项时，给 `query.command.search` 指定 `mode="compatibility"`。

```python
workspace = ue.content_graph.export_workspace(
    target,
    name="current",
    profile_id="llm_authoring",
)

workspace.result.raise_for_error()
print(workspace.path)
```

同一入口默认 `export_mode="committed"`：消费该目标、工作区与 profile 上次成功发布后，已有实际提交证据的累计 HJSON 修改和 UE 联动。
独立 UE 变化用显式 `export_mode="incremental"` 同步；`export_mode="full"` 完整重建。首次空目录完整初始化。
领域没有完整提交观察、旧记录缺证或同步未完成时，返回可用诊断与 `workspace_refresh.status="pending"`，不隐式同步外部 UE 状态，不重放原生修改。显式 ordinary incremental/full 仍可按其语义同步。
成功发布同时更新基线、消费已覆盖记录，失败不消费；导入自动刷新共用此机制。生成写回、联动、数字/别名归一不是新的 HJSON 作者编辑，
无额外修改时下一次 import、committed 和 ordinary incremental 均不重复识别同一变化。独立工作区、未覆盖和晚到记录不因别处导出而清空。
`workspace.result.payload.export_mode` / `export_reason` / `consumed_commit_count` 说明本次实际行为。
成功发布或确认无需发布的 `committed` 回执中，`has_unapplied_edits` 表示本次核对的同一目录是否仍有未导入的作者修改。它依据已区分已应用输入的编辑单元和结构修改生成。缺少确切依据或刷新仍为 `pending` 时省略此字段。即使 `export_reason="no_pending_commits"`，目录也可能留有作者草稿。
Level 按实际组件、Actor 和已知结构/引用依赖观察；其他已接入原生 operation 的领域复用其真实 before/持久读回。完整观察或归因不能成立时报告 warning/pending，不能把“当前完整 World－旧发布基线”当本次变化。局部路径不保证固定耗时或任意未知回调全场景覆盖。
可选 `workspace_format="v2"|"v3"|"v4"|"v5"|"v6"`。新空目录默认 `v6`，新建目录的机读库存与捕获基线合并写入按领域路径命名的 `.uair` 分片。显式 `v2` 至 `v5` 保留对应的工作区 schema 和发布方式，默认 `v6` 使用 `/6.3`，机器行和字段按分片内实际字节位置读取。已有 `/6.2` 目录沿用原有分片编码。`/6.1`、`/6.2` 和 `/6.3` 均按 `examples/index.hjson` 的业务文件键读取可共享的指引正文。早期 `/6` 目录继续使用原有逐文件指引。既有 v4、v5、v6 目录省略格式时沿用原格式。v6 的机器基线用同一代际保存的世界路径和行内属性名还原 Level 属性身份，保留每行实际捕获值。`/6` 和 `/6.1` 沿用机器 HJSON 的 UTF-8 字节区间，公开作者文件仍为普通 UTF-8 HJSON。显式格式决定公开布局；读取新建目录的程序还需支持 `owner_path_v1` 的 UMB2 记录。切换 v5 或 v6 编码也使用空目录。保留原目录的草稿与格式。Editor 重开后，显式 full 可从已验证基线识别未应用的 Actor／组件成员，返回 `workspace_incremental_unapplied_edits` 并保留草稿；该结果不会为以后的热增量建立已发布起点。回执返回实际格式。当前开发树的局部目录导入/committed要求资料齐全的同代 `/4`、`/5` 或 `/6` 系列，不再自动重建旧完整Source、基线、layout或历史bootstrap。缺项返回`workspace_dataflow_handoff_missing`，诊断给阶段、字段、对象、实际/预期和负责producer；不自动full准备或替用户换目录。显式v2/v3完整输出不表示旧目录局部导入/committed仍兼容。已有作者字节不因失败或full静默覆盖；已提交native保原custody、只合法refresh，不重导。`/3` 至 `/6` 按真实变化文件发布，跨代/并发作者保护仍有效。
原生应用成功而刷新失败的回执会禁止重放。有效 committed 记录可通过同工作区 export 恢复；缺少可信历史/基线时按诊断用 incremental/full 或新名称恢复，不直接重试同一次 import。

随后通过文件工具直接编辑导出的普通 HJSON。增删属性、节点、连接和结构项不需要
Python 解析/重写脚本；大量重复生成或计算变换才按需脚本化。文件编辑结束后，新的
Client/Python 进程可以继续导入，不必重新导出或维持原对象存活：

```python
workspace = ue.content_graph.open_workspace(target, name="current")
result = workspace.import_changes()
result.raise_for_error()
```

`open_workspace` 只用同一项目、target 与短 name 恢复目录句柄，不连接服务端、不读隐藏清单、
不导出或写入目录，因此不会覆盖尚未应用的文件编辑。它的 `workspace.result` 是 `None`，
不伪造导出成功；目录是否存在、目标是否匹配、基线是否有效由原服务端导入链判定。
已有项目内目录可传 `open_workspace(target, path="tmp/my-workspace")`，沿同一typed handle、
导入和恢复职责处理；path为项目相对路径，与非默认name互斥。named导出的便利行为保持。

导入由 SDK 内部推进既有 operation，正常仍返回最终业务 `Result`。传输超时不表示导入未执行；
取得接受响应中的 operation 后，SDK 保留本次操作 custody，后续超时结果的 `error.recovery_action` 给出 `resume_import:<名称>`。
使用 `ue.content_graph.resume_import("该名称")` 取得同一导入的最终结果，不重新调用 import 重放修改。
Editor重启后，resume_import先沿原operation owner恢复；内存结果已不可得时，服务端可按原request
关联原Authoring durable记录并返回typed durable_journals。结果仍可能是unknown，不能把持久读回
或新Editor可用当成commit成功。以返回handle.inspect取得权威状态，再按它的实际恢复选项处理，
不手造journal身份、不重放native请求；旧材料无唯一归属时保留unknown和备份。
失败/pending结果及原operation checkpoint也保留已收到的typed custody，恢复不会改写原始终态收据。
原生已确认提交而目录同步未成时，仅续同工作区committed刷新；custody文字提示不能代替实际handle。
首次接受响应本身未取得时没有可用恢复 handle，同样先核对实际状态，不能直接重放。

`ue.asset_durable.discover()` 通过既有 operation owner 只读发现仍活动的持久记录，返回含
typed `durable_journals` 的 `Result`；它不接管记录、不执行恢复，也不重放请求。先 inspect
返回的 handle，再依据实际状态选择其恢复动作。发现记录或磁盘读回并不证明原 operation
已经 commit；无法确认的内存恢复仍保留 unknown。

当前公开命令集合以 C++ 冻结 `FUeAgentImmutableCommandRegistry` 的正式 manifest
为唯一依据，覆盖 Query discovery、Read/Export、Reference CRUD、
SimpleAuthoring、Timeline/Spatial、GraphCompound、Destructive/Import 与
LongRunning/Session 等模块。命名方法全部由该 manifest 生成，Python 不手写或
补充第二份命令列表；硬编码命令数量既不是同步机制，也不代表每条 command 都已
获得完整 E3/E4 真实 UE 证据。

需要显式使用旧通用工厂或草稿菜单尚未覆盖的类型时，以 `create_command="asset.object.create"` 调用
`asset.factory.candidates`，只使用返回的可读名称，必要时附带必要的短语义 `select`，
再交给生成 SDK 创建方法。服务端 factory reference 和 catalog revision
只由服务端内部拥有，不是模型输入。factory catalog、官方插件可用性和不支持语义只由服务端拥有；
SDK 不扫描源码、猜 class path、弹出交互配置窗口或在插件缺失时伪造成功。

`content_graph.compound` 的领域合同要求 `input.sections`。SDK 不在客户端
补业务默认值；完整 authoring Export 需要的 sections 和 closure 默认由
服务端 `content_graph.export_workspace` command 统一拥有。

导出 HJSON 本身只承载可编辑字段、enum 和必要元数据；机器身份与并发基线留在服务端隐藏
manifest 中。缺失结构项时通过
command search/usage 找到生成 SDK 方法，并使用节点、Actor、Component 或 Module 查询补齐可读候选。导出不足且搜索也无法覆盖时报告能力缺口，不回退到 Python 业务实现。

Item 可带只读的 `unit.definition` 可读引用，指向共享 `definitions.hjson` 中的值类型定义及其字段定义。
编辑业务值时保留此引用；它不属于 `unit.values`，不能用修改定义引用来改变实例身份或类型。
只在实际导出带有该字段时读取，不为其他 Item 自行补造定义。

普通属性行同样区分 `type`、`value` 和可选只读 `definition`：`type` 是稳定值类型，基础类型不加定义序号；enum/struct 保留完整原生路径，bitmask/PCG selector 还保留其专用类型标识。约束、候选和元素模板按 `definition` 在所属 `definitions.hjson` 中读取，不能用 `type` 查完整属性定义。定义引用只在当前导出目录有效，编辑值时保留它。

已有格式工作区通过 `content_graph.export_workspace(target, name=...)` 得到
`HjsonWorkspaceHandle`，或通过 `open_workspace(target, name=...)` 打开已导出的目录，
再用 `workspace.import_changes()` 导入；绝对路径只由 SDK 和
wire 私下持有。目标类型、解析、Planning、执行、验证、保存和读回事务全部由 C++
服务端负责。领域 mutation
意图写在对应 HJSON schema 中，不存在旧 `intent` 或 `dry_run` 公开参数。
这种格式的编辑使用 Export 产生的同一工作区根目录；目录编辑所需的
target、workspace manifest 和并发基线由服务端从隐藏 manifest 恢复，调用方不读取或回填。
普通编辑只修改模型可见 HJSON；不得修改
`.uai/workspace.hjson` 的 machine inventory、identity、revision、content/edit hash 或
fingerprint，服务端 Import 会依据该不可变基线重算已编辑 unit 的当前 hash 与语义指纹。
`workspace.import_changes()` 也不解析或刷新这份隐藏基线；多个 unit 可以按不同 pointer 共用同一
普通文件，unit 的语义摘要不能替换为整个文件的摘要。文件与指针合法性继续由服务端导入入口校验。
HJSON 失败的公开定位位于 `result.error["diagnostic"]`：`diagnostics` 汇总多个可靠错误，
`source_file/line/column/json_pointer` 定位输入；`unchecked` 指出因语法、结构或依赖失败而未检查的范围，
嵌套 `cause/diagnostics` 也可携带各自的 `unchecked`。公开诊断不再输出由空列表推导的 `complete`；
未列未检查项不表示已检查全部输入。单错误可以直接使用顶层诊断。`raise_for_error()` 同样展示这些
已经公开投影的字段，不再仅显示通用失败文字；SDK 不自行解析 HJSON，也不改变错误输入后重试。
SDK 的 `Error.diagnostic` 同样保存结构化公开事实，CLI 和项目 runner 整体传递。协议拒绝同样携带
`error.diagnostic`，SDK 的 `ProtocolError.diagnostic` 原样保留该对象及嵌套原因，不再从 message-only
的旧协议错误重建诊断。普通业务值中的 `identity/hash` 等键不作为过滤依据。本地路径、配置、
参数错误在产生点写明字段、必要值与已有文件位置。PIE 启动、持久绑定检查和操作恢复失败保留
已有服务端诊断，仅补恢复状态，不把失败重新变成笼统的本地提示，不从 `str(error)` 反解析原因。
配置读取错误不会回显认证内容；continuation 错误只公开字段名和状态，不公开机器身份或 revision。
未绑定文件的输入错误以 `semantic_pointer` 定位语义字段；仅有该字段时不代表已知文件或行列。
原始位置和原因在领域交接、回滚事实补充后继续保留，不需要调用方解析私有错误文本。
复杂值比较由源头递归产生具体字段/元素路径及必要的 `expected_value/actual_value`，后续仅补来源与上下文；
公共摘要不会把差异值替换成相同的字段数量。`*_value_present: false` 表示缺失，和显式 null 不同。
工作区冲突在同一路径保留 `proposed_value`；编辑发生在不同路径时，保留独立的结构化编辑差异。
导入准备阶段的属性类型断言也在产生处绑定原 workspace 来源；类型定义仅存在于隐藏元数据时，
返回所关联公开属性的文件与位置并标 `related_input`，不将该位置冒充错误类型字段。领域返回的语义指针
由公共 document source binding 解析回原文件，不要求 SDK 读取或重建来源映射。
首次导入和 single_file 同样保留原始 AST 来源，内部转换出的 World/HLOD 文档使用来源映射返回原文件。
已知字段定位到原字段；缺失字段或原生错误仅能关联父级时明确标为 `related_input`，不使用内部重排后的行号。
外部输入的 factory、skin-weight、localization 也属于 `import_workspace`：原始来源贯穿准备、参数校验和
委托执行，参数错误映射回 source/options/target_policy 字段；最终 lifecycle 诊断包含回滚追加原因。
公共操作的持久验证失败使用同一 `error.diagnostic`：已声明的 `verification` 整体保留，
其中 `targets[].comparison.differences` 保留比较器的 `kind/path/left/right`，`targets[].target` 给出业务
类型、角色与结构化 selectors；path 中的 entry 使用本次比较的短索引，如
`/entries/0/value/triangle_count`，不暴露复合内部身份。类型化 identity/revision 证据去除机器信息，
普通业务属性同名字段仍保留。验证状态、结果及嵌套事实不由诊断出口重新挑选。oracle 无法读取时，
`cause` 给出实际 oracle 阶段、原因码及结构化下层诊断。普通指令/原生失败原因由服务端公共出口
传递源头显式构造的 `diagnostic.message`；嵌套原因使用自身错误码，位置、子诊断、未检查范围、修正建议和
预期/实际值逐层保留。显式私有上下文和机器身份不公开；SDK 不自行从未知私有文本猜测诊断。
这些字段同时适用于 SDK 与 CLI；`state_unknown` 或 `retry_safe=false` 时不能据失败自动重放写入。
候选查询保留源头目录覆盖与支持缺口，不能用匹配数等于返回数代替完整覆盖。已知缺口返回结构化失败；
SoundCue、MetaSound、UMG 的已声明部分目录能力继续可用，成功 payload 的 `diagnostics` warning 说明范围。
创建候选返回原名并保留内部独立身份，实际歧义返回短 `choose` 字段供 `select` 重试，不从拼接名称重建身份。
同名不同模块、目录、函数库或原生配置保留可读区别；来源 breadcrumb 由服务端投影，只在必要时作为
一项或两项选择字段返回。查询用 `select`，草稿的候选对象用 `candidate.select`，只取一项完整选择。蓝图创建节点可由实际连线及默认值的输入名唯一排除同名候选时，直接提交即可。
MetaSound 创建选择与原生 Builder 一致：同 class 的主版本选择其当前最高次版本，旧次版本不列为独立可创建选项。
已有有效静态或动画 SparseVolumeTexture 可用同一 workspace 流程编辑设置：在实际导出的
`properties.hjson` 中修改 `AddressX/Y/Z` 的原生 `TextureAddress` 值，以及
`StreamingPoolSizeFactor`、`NumberOfPrefetchFrames` 等流送字段，再 import 并独立 export 读回。
保留导出的 type/value 形状与其他字段；材质通知、帧缓存重建、流送刷新和保存重载由服务端与 UE 原生逻辑承担。
内部 Frame 不作为独立资产创建或编辑，体素来源仍由原生 importer 负责；此设置流程不提供空 SVT factory 或 VDB 转换器。

已有 SubUVAnimation 也使用该 workspace 流程：`SubUVTexture` 以导出的资产路径或 `null` 表达，
`SubImages_Horizontal/Vertical`、`BoundingMode`、`OpacitySourceMode`、`AlphaThreshold` 沿用导出的原生字段和值。
只编辑需要变更的行；清空源纹理不会隐式重置其余属性。UE 原生通知重建派生包围几何，源纹理内容保持为引用输入，
SDK不重写像素或实现几何生成。导入后重新 export 核对引用和设置；此编辑流程不承诺空资产 factory 创建。

TextureCollection 可由公开 factory 候选 `Texture Collection` 创建，再通过普通 workspace 编辑 `Textures`。
保留导出的 `object_ref[]` 形状，value 数组使用纹理资产路径或 `null`；顺序、重复项、移除和空数组均可表达。
导入后独立 export 核对；错误类型引用会被拒绝。资源集合和引用材质更新由 UE 原生逻辑承担，SDK 不改纹理像素或启用 bindless。

Texture2DArray 的公开创建候选名为 `Texture 2DArray`，须消费实时查询返回的名字。
普通 workspace 的 `SourceTextures` 使用有序纹理路径数组；重复项合法，空数组清除生成内容，null或无源数据纹理会拒绝。
UE负责尺寸、格式与gamma转换。源列表与格式设置一起变更时，先生成源再应用本次明确修改的格式字段；
未修改的设置可能随原生来源通知重新推导，导入后独立 export 核对最终值。此流程不替代外部DDS importer。

TextureCubeArray 的公开创建候选为 `Texture Cube Array`，同样编辑普通 `SourceTextures` 有序数组。
每个引用代表一个Cube；可使用一致的六面来源或单图long-lat来源，尺寸/格式/面数不匹配会拒绝，不自动转换成兼容来源。
空数组清除生成Source和资源。它与Texture2DArray共用属性解码、源优先的分阶段应用和事务；Cube面生成仍由UE负责。

TextureCube 可由实时候选查询返回的 `Texture Cube` 创建。导出普通 workspace 后，编辑 `source_input`
的 `value` 对象：按 `positive_x`、`negative_x`、`positive_y`、`negative_y`、`positive_z`、`negative_z`
填写六张现有 Texture2D 的资产路径。六张来源须有有效、单切片、正方形且尺寸/格式一致的源数据。
PNG 来源可先通过 [Factory 导入](active/t28_external_factory_import.md) 创建；SDK 不拼装像素。
本次明确编辑的纹理设置与六面生成一起提交。导入后独立 export 核对最终设置；六个引用是一次性输入，
重新导出会返回空模板，不表示保存了引用数组。整份空模板不发起生成，部分填写或 null 面会被拒绝。
生成内容的保存重载和失败恢复由公共事务承担，来源资产不修改；内部 Source 摘要不会出现在可编辑 HJSON 中。

VolumeTexture 的公开候选为 `Volume Texture`，同样消费实时查询返回的名字创建。
普通 workspace 的 `source_input.value` 使用对象内的 `slices` 有序资产路径数组，
按数组顺序生成深度切片。接受1–512张尺寸/格式一致、具有有效单切片源数据的Texture2D，允许非正方形切片。
空数组表示未提交生成输入；null或不兼容来源拒绝。成功后原生逻辑清除旧Source2DTexture/TileSize，
重新export返回空输入模板；切片引用不是持久数组。公共事务覆盖生成Source和旧来源元数据的保存重载及失败恢复。

当前 Sequence 普通目录按导出的 categories、root_tracks/tracks 及嵌套 sections/channels/keys 编辑；
既有 Float 轨道支持改显示名、删除与清空，未知新轨道写前拒绝。
track/section的properties按类别使用公共type/value与递归稀疏编辑，object_property_definitions提供集中定义。
DisplayName只由display_name编辑，SectionRange只由range编辑；原生section模板同时提供属性默认。
String/Bool/Integer/Byte/Float/Double/Color/Vector/受支持Transform 的 scalar channel 与 key 复用公共集合，Double 保留原生精度；
String的value_lexeme保留完整文本，空字符串default与未设置不同，不提供虚构tangent/外推属性。
ObjectPath以value的path/null及value_definition表达引用，不与value_lexeme混用；null key合法，null default等于unset。
track_kind保留导出的原生类名，不作为创建选择器；Vector新section模板继承实际维数。
Bool值只接受true/false词法，不接受数字强转或伪造key切线字段。
Integer使用严格int32词法/范围，channel.properties支持原生插值开关。
Byte无Enum时为0..255；有Enum时从value_lexeme_definition选择原生名，新key遵守显式选择要求。
新增section直接使用section_definitions中所属轨道引用的原生通道模板。
key.properties通过公共Struct codec编辑插值/切线，省略字段保持；value_lexeme仍唯一持有key值。
key_definitions按轨道和channel引用含原生默认与属性/枚举定义的模板。
channel_definitions说明channel.default的is_set有值/无值分支及channel.properties前后外推。
具体已验证范围见
[Sequence workspace contract](active/t22_sequence_domain.md)，不由原生完整 structure replacement
或初始化合同反推普通目录支持范围。Localization target 使用
显式 create/update/upsert/remove。字段省略、preserve、remove/null/default 的适用性只由
对应服务端 schema 决定。并发、授权和验证信息由服务端从隐藏 workspace manifest 与内部验证上下文恢复。

领域 candidate 返回值由服务端定义。已有 Export→编辑→directory Import
的模型可见 semantic workspace 中，新 keyed item 直接写最小可读 `name: ...`；map key
使用 owner 作用域内的短可读 alias，精确实例身份由隐藏映射持有。服务端公共 projection
只在内部构造 hidden candidate。不得在这类 structure HJSON
中写旧的嵌套 candidate envelope。只有领域教程明确给出的完整 legacy/domain document 才服从
其自身 legacy candidate envelope。候选 selector 只允许 `name` 与必要的短语义 `select`；明确知道且当前导出声明的 `class_path`、`asset_path`、
factory 等字段可以作为 assertion，但不要求复制完整搜索行。Blueprint node 候选公开的
function/event/variable/node 语义字段也只能在当前导出、生成 SDK 或正式 schema 明确暴露时作为 assertion；不得从
显示名合成，且内部 `native_action_signature` 不公开。graph/pin、SCS parent、World/level、stage、
placement 和稳定实例身份属于结构上下文，不得混入选择器。
服务端在首写前从同一 UE 原生 owner 重枚举并唯一解析选择器，再调用同一
action/spawner/factory。SDK 不重建 node class、Component class、asset factory 或 asset
mapping；candidate query 不返回 revision；Import 的并发基线也由服务端隐藏工作区证据持有。
现行蓝图草稿在图、引脚或 SCS 父组件位置用 `asset.find(want="addable")` 发现候选。Level 原生放置菜单由 `world.actor.candidates` 查询。

三种 carrier 在 C++ source loader 中先收敛为同一个只读 resolved source。服务端在隐藏
证据面维护来源完整性、语义等价性和目录基线，因此仅改变 inline、single-file、directory
或空白/字段顺序不会改变业务计划。以上证据均为服务端内部合同，调用方不读取、构造或传入。

成功的 `content_graph.export_workspace` 返回最小公共状态 `{"status":"succeeded"}`。
已发布后的清理异常额外返回 `warnings`，不改变成功状态；无需因此重复导出或导入。
语义目录 `import_workspace` 成功后额外返回 `workspace_refresh: {status: "refreshed"}`：服务端已经沿
原 exporter 将输入目录整理为标准结构和新基线，保留无关用户文件；可继续编辑同一 workspace，
不必手工清理临时创建表达或再次 export。非目录输入与旧版结果没有该刷新承诺。
生成分片的归属由 publisher 收据维护；替换图时省略旧引用不使原生成文件变成用户文件。
用户额外文件在后续连续刷新中仍保留。旧收据无法区分来源时，仅合并同路径且字节相同的内容；
不同内容的冲突不会静默覆盖，按下述已应用后失败边界恢复。
`workspace_refresh.warnings` 仅描述成功发布后的清理问题，不应因此重复 import；
它与下述旧 durable 事务恢复警告具有不同的来源和处理含义。
服务端仍必须在返回成功前完成该领域所需的
apply、compile/settle、save/reload 和内部独立读回；这些执行证据不作为默认
模型结果重复回显。需要确认实际持久状态时，调用方应使用正式 Query 或重新
Export；失败仍返回稳定的 typed failure，SDK 不补真值或把部分结果升级为成功。

成功的语义目录导入另返回 `execution_timing`（`scope: "server_directory_import"`）：
`source_prepare_seconds`、`domain_import_seconds`、`workspace_export_seconds`、
`workspace_refresh_other_seconds`、`total_seconds`。这些秒数由现有服务端入口计时；
domain_import 包含内部规划、应用、更新、保存和读回，尚不拆分这些内部阶段；refresh_other
包含刷新目录准备、发布和清理。它们不包含客户端等待/网络或模型时间，不改变成功与恢复语义。
非目录输入和旧版本结果没有这些字段，不将缺字段解释成零耗时；调用方可另记录本次调用墙钟时间。

`content_graph_import_applied_workspace_refresh_failed` 表示资产已经应用，但目录刷新未完成。
`Result.error["diagnostic"]` 保留 `asset_applied: true`、`retry_import: false`、
`retry_safe: false`、`transaction_status: "committed"`、底层 `cause_code` 和
`recovery_action: "export_current_asset_to_new_workspace"`。不要重放 import；处理原因并重新
export 到新目录后继续。已应用后的结果编码失败也使用同一恢复边界，不伪装为未发生写入。

导出发布或 `workspace_refresh` 成功后，若发布日志更新、备份或临时目录清理失败，
`warnings` 数组返回公开诊断对象，包含 `code`、`severity: "warning"`、`message` 及必要的目标、
位置和原始原因。调用方完整保留对象，不再只提取错误码；这些警告不撤销已确认的发布结果。
`artifact_published_result_invalid` 表示工作区已发布、但响应编码失败；诊断保留 `transaction_status: "committed"`、
编码原因和已产生的警告，`retry_safe` 为 `false`。先读取已发布的工作区，再决定是否重新导出。

若本次操作的公共恢复层新恢复了旧事务磁盘并保留崩溃前的未确认内存快照，import 结果额外包含
`warnings: ["durable_disk_restored_memory_preserved"]`：原磁盘状态已恢复，journal、磁盘备份和
内存快照继续保留，旧事务不再自动覆盖后续编辑。此提示不表示内存恢复完成，也不把旧失败改为成功；
此提示描述旧事务恢复，不表示当前 import 未保存；仅扫描到先前保留的历史材料不会重复提示。
调用方无需读取或同步隐藏身份和快照。

`content_graph.compound` 的单节与多节查询都按业务类别返回
`{"sections":{"summary":[...],"items":[...],...}}`。独立的 `content_graph.diagnostics` 使用 `{"entries":[...]}`。只有
有界部分结果才增加 `more.returned_items` 与 `more.total_items`，完整结果不含 `more`。
公开选择字段仅有 `containers`、`items`、`endpoints`、`owners`、`fields`、`roots`；优先使用
短可读别名；重复名称使用稳定数字后缀，只有跨图歧义才使用 `GraphAlias/NodeAlias`。查询面不向模型公开 GUID、hash、
cursor 或 opaque internal ID。`more` 是不完整提示；调用方通过缩小业务条件或提高有界上限重查，
不读取或回写机器 continuation。

读取已知 Level 字段时，在 `properties` 单节的 `options` 中同时传当前公开
`owners` 和 `fields`，例如 `{"owners":["actors/MyActor/components/MyComponent"],"fields":["bVisible"]}`；
名称须来自当前公开层级，不用 managed ID 代替。此选择在普通 Level 的属性值捕获前生效；
`items` 单节保留所选对象的身份和请求的 geometry。单节默认值沿用其原生查询合同。

`content_graph.diagnostics` 只读取当前已有的原生诊断，不隐式编译、运行或打开资产编辑器。
返回的 `kind="coverage"` 条目列出实际来源及 `observed/pending/stale/unavailable/not_applicable` 状态；
`kind="diagnostic"` 条目含来源、位置、严重性、代码、消息及适用细节。`severity` 仅筛选问题条目，
不隐藏覆盖状态。Niagara 共用现有编译与 Stack 检查；Blueprint 系列和其他图使用已有节点消息，
Blueprint 另给编译状态；材质读取已存在的 feature/quality 资源，函数使用已打开的原生预览；
PCG 读取保留的组件执行日志。空问题列表只表示这些来源未报告问题，不能证明从未运行的 PCG 已通过，
也不能把 pending、stale 或缺少预览资源当成成功。Niagara emitter 问题可把 `details.emitter`、
问题 `message` 和修复 `description` 分别用于 `stack_issue_fix` 现有的 `emitter_handle_id`、
`issue_id`、`fix_id` 参数；名称须唯一，隐藏身份不需要交给模型。System 级或无修复的问题仍按诊断编辑。

TextureGraph 的节点、连线和参数 mutation 已转为 dormant，普通编辑只走公共 HJSON workspace；
`graph_validate_evaluate_settle`、artifact capture 与 bake 继续作为 active 的验证、产物与过程能力，
并与 HJSON mutation 共用服务端 AssetDurable owner。该 owner 在同一次操作中读取并冻结当前资产状态，并在后续阶段或
首写前重新检查；模型不传递 settle/bake revision。bake 会在源资产未持久化、内存状态仍脏、
操作期间状态改变或目标冲突时 fail closed。`runtime_probe` 是不持久化的当前状态读取，只接受
自身正式参数。

文件 artifact 的绝对 locator、artifact id、publisher identity 与 content hash 只留在 SDK machine
envelope。模型通过 `result.artifacts` 取得 `ArtifactHandle`；需要读取时调用
`artifact.materialize("tmp/<task>/name.ext")` 保存到短项目相对路径。已有文件字节完全一致时复用；
内容不同时默认选择 `name-1.ext` 等空闲名称，不覆盖。实际路径从返回的 `ProjectFileHandle.path` 获取。
`on_conflict="error"` 要求精确路径，冲突时报告 `artifact_destination_exists`。同内容复用仍适用。
SDK 独占创建目标，复制失败清除本次创建的残缺文件；原产物和已成功的 UE 操作不受影响。
保存失败只重试同一 artifact 的 `materialize`，无需恢复、重新截图或重放生产操作。
SDK 不把原 locator 放进 payload/repr，也不自动生成需要模型搬运的 GUID/hash 文件名。

需要按 command name 调用时使用同一个 Client：

```python
result = ue.execute("editor.session", {})
```

命名方法、`Client.execute()` 和 CLI 共用相同的 Client、Protocol 与 Transport。
它们不会在 Python 侧选择业务 route、补业务默认值、重试 command，或重新判断
服务端 Result。Unicode、任意精度整数、显式 `null` 和失败均由私有协议信封无损保留；公共 Result
递归移除协议、完整性、continuation、本机路径和收据身份，UObject/用户业务字典的 key 保持原样。

## Editor startup lifecycle runner

默认连接并复用用户已经运行的 Editor。任务确实需要自行启动 owned Editor 时，使用项目
`scripts/ue/StartUaiEditorLifecycle.ps1`；不要在业务脚本里手工拼接 `RunEditor.ps1`、端口轮询或进程清理。
runner 从现有 runtime-settings bridge 取得非敏感 loopback descriptor，通过 `RunEditor.ps1` 默认启动
保留任务栏入口、不激活的最小化 Editor。`-Minimized` 显式选择默认方式，`-Visible` 显示并激活，
`-Offscreen` 才使用隐藏、离屏、unattended 模式；三者互斥。启动完成后不持续干预窗口。

startup runner 以认证后的 `editor.open_assets` 短公共结果证明 UAI command edge，并在自身 machine receipt
中比较 endpoint owner 与本次 launch 的 PID/start-time/executable identity；这些进程身份不进入 command
payload 或 public summary。两项均成立后 `uai.editor_startup_lifecycle_receipt.v1` 才能标记 `ready`。裸 TCP、
`connection probe`、进程存活或窗口出现均不能单独证明 readiness。非 ready 路径形成稳定失败码，并只清理
本次 owned process tree；启动 runner 不拥有正常退出终态。

runner 在启动前识别同一项目的既有 Editor，并以 `preexisting_project_editor` 立即结束，而不是再次启动后等待。
启动后分别跟踪启动日志出现、Editor 初始化、UAI 启动报告和认证公共探针；对应失败为
`editor_start_evidence_missing`、`editor_initialization_timeout`、`uai_startup_timeout` 与
`uai_authenticated_probe_timeout`。启动及阶段等待期限默认均为 `0`，不按耗时自动判失败；调用者显式传入正数时才启用对应期限。
进程退出、启动日志中的实际失败及身份不匹配仍正常报告。`RunEditor.ps1` 不强制关闭 Live Coding，沿用 Editor 配置；UAI 插件 C++ 修改仍须关闭 Editor 后正常构建，不使用 Live Coding。

```powershell
pwsh -NoProfile -File scripts/ue/StartUaiEditorLifecycle.ps1 `
  -UERoot <UE-install-root> `
  -ProjectPath <project.uproject> `
  -ReceiptPath tmp/<run-id>/editor-startup.json
```

`InvokeUaiCommand.py --mode runtime-descriptor` 仅向该生命周期入口投影 transport、loopback port 和 token
transport；它不输出 token，也不携带 PID、attempt 或 terminal state。

## 保存指定 Editor 资源

保持 Editor 打开时使用同步入口：

```python
result = client.editor.save_resources(resource_refs=["/Game/MyScene"])
# 业务失败也保留逐资源结果，先检查 result.payload 的 resources / remaining_dirty_resources。
result.raise_for_error()
```

CLI：`ueagentinterfacecmd exec editor.save_resources --params-json '{"resource_refs":["/Game/MyScene"]}'`。
可直接指定任意持久资产的 package/object 路径，也可取 `editor.dirty_resources()` 的 `resource_ref`。
所有已挂载内容根（包括插件）使用同一包级原生保存，不要求资产类型专用入口；未加载的现有包自动解析加载，
首次创建的内存包也可保存。object 路径规范化为 package，配置沿用 `config:engine` 等原始值。
只处理明确请求的资源及 UE 原生所属外部包、地图 persistent level 的 build data；父包 clean 时仍保存其
dirty 附属包。其他被引用资产保留原状态；空数组不保存任何资源。原生清理空包时确认磁盘文件已删除。
已持久且未 dirty 的资源返回 `unchanged`，无需依赖 HJSON 内容变化。
`resources` 逐项给出 `saved|unchanged|failed`，失败项有 `reason`；存在失败时 Result 失败并保留这些结果，
其余独立资源继续处理。`remaining_dirty_resources` 包含仍 dirty 的资源，`editor_open=true`；
未请求的配置或资产不因本次调用被保存。关闭 Editor 仍使用下面的生命周期 runner。

## Editor safe-exit lifecycle runner

生成 binding 会精确暴露 `client.editor.safe_exit(dirty_resolution,
external_witness)`，但 `external_witness` 不是普通业务参数。安全关闭 Editor 时使用项目正式
runner `scripts/ue/SafeExitLifecycle.py`；它保持 Python SDK 的单 command 转发边界，同时负责
外层进程身份、heartbeat、两阶段不可变回执和 terminal 解析。不要在业务脚本、Connection TOML
或 CLI 参数中复制这套生命周期状态。

提供 `.uproject` 和任务专属输出路径，由 runner 解析本项目唯一 Editor 及公开 SDK 连接；
普通调用无需手工取得进程身份或建立 Connection TOML。`reject` 不接受资源列表；`save` 使用重复的
`--save-resource <resource-ref>`，`discard` 使用重复的 `--discard-resource <resource-ref>`。
资源引用来自 `client.editor.dirty_resources()`，包含所有持久内容挂载根的已加载 dirty package 和
`config:engine`、`config:game` 等六类支持配置；服务端与同一公共 dirty 集合做 exact-set 比较。
保存配置保留 UE 原生层级与差异写入，并读回确认实际文件后才清除 dirty；无法确认时报告失败并保留 dirty。
丢弃不会持久化该文件的内存变更。
`--output` 位于内部协调目录之外，是本次调用的公开结果摘要；重复使用该路径会原子更新为当前结果，
不会保留上一调用的拒绝状态。内部 attempt 的两阶段回执继续保持不可变。

成功输出为 `uai.safe_exit.terminal.v1`，必须同时具有 `terminal_status=succeeded`、
`exit_requested=true`、`process_exited=true`、`force_kill=false`、`exit_code=0` 和匹配的两阶段摘要。
runner 将非零退出码或退出码不可用报告为 failed；预览世界和资产编辑器通过 UE 原生关闭顺序收尾。
dirty reject 输出 `uai.safe_exit.runner_result.v1` 且 Editor 保持运行；外部等待超时保留精确
coordination root 并返回非成功状态。`transport_disconnected` 本身不表示退出成功。

失败摘要的 `diagnostic` 保留公开结构化原因、对象、输入位置、嵌套 cause 与 unchecked；
命令拒绝来自 `Result.error.diagnostic`，已接受操作的失败来自生命周期 payload 的 `diagnostic`。
runner 不读取旧 `operation_error.detail`，也不从错误码重新生成原因。
pre-exit 回调提交成功回执失败时，尽力发布同一 attempt 的 `pre_exit_failed.json`
（`uai.safe_exit.pre_exit_failed.v1`），记录具体创建目录、编码、写入或发布阶段的诊断。
runner 验证它与退出进程回执属于同一次退出后，返回 failed 和原诊断。若故障使两种回执都无法落盘，
只能报告缺少可验证的 pre-exit 回执，不能据此断言回调未运行或某个具体 I/O 原因。

## Command discovery

不知道 command 名称时，只在 `query.command_search` 使用少量短正向关键词；关键词优先使用
稳定的领域名、对象名和动作名，不写问题句、否定条件或背景叙述。成功 payload 只含去重后的
`commands` 名称数组。选中一个或多个名称后调用 `query.command_usage`；它以 command 名称为 key，
返回 Python 最小调用示例。CLI 紧凑输出另附 `required_params`，直接从同一生成 binding 列出必填顶层参数名与类型；SDK Result、JSON stdout 和报告保持原结构。公共 import、connect 和 Result 处理不在
每项重复。参数已经明确时直接执行选中的 named method；嵌套字段、枚举或 variant 不明确时，
按需使用本地 [describe](#parameter-schemas)，不通过执行业务方法探查参数。
基础参数的 `schema_available: false` 不代表策略没有结构；返回 `variants` 时先选择相应
`--variant`。该策略仍无结构时，再查所属领域合同。
领域语义、失败和验收说明在 `docs/active/` 的相应文档中；公开 search/usage 不返回完整教程或失败目录。

```python
import uai

with uai.connect_project() as client:
    search = client.query.command_search("asset registry record")
    usage = client.query.command_usage(["asset.registry_record"])
    # usage.payload["usage"] 直接给出每个 command 的 named 最小调用。
    # 包名按 UE 的同名主资产规则查找。显式对象路径保留原对象名。
    result = client.asset.registry_record(target="/Engine/BasicShapes/Cube")
```

需要动态调用时使用 `client.execute(command, params)`。机器版本校验由 SDK 和 wire 内部完成；
模型不输入或输出 hash、digest、fingerprint、GUID、raw wire 或 correlation identity。
参数结构按需 describe，领域行为查所属合同，不在 search/usage 结果中复制完整 schema。

CLI 走同一 Client、Protocol 和 Transport：

```powershell
ueagentinterfacecmd exec query.command.search `
  --params-json '{"intent":"asset registry record"}'
ueagentinterfacecmd exec query.command.usage `
  --params-json '{"commands":["asset.registry_record"]}'
ueagentinterfacecmd exec asset.registry_record `
  --params-json '{"target":"/Engine/BasicShapes/Cube.Cube"}'
```

## CLI

普通单次查询直接执行 CLI，参数内联，结果写到 stdout，无需临时 Python 或参数/结果文件。
默认自动发现当前本地项目；`--project` 显式指定项目，`--connection` 指定独立连接，两者互斥：

```powershell
ueagentinterfacecmd connection show
ueagentinterfacecmd --project D:/Projects/MyProject exec editor.open_assets
ueagentinterfacecmd --connection connection.toml connection probe
ueagentinterfacecmd exec query.command.usage --params-json '{"commands":["editor.session"]}'
```

参数来源三选一：

- `--params-json '{"intent":"editor runtime inspect"}'`
- `--params-file params.json`
- `--params-stdin`

不提供参数时发送空对象。参数输入仍为 JSON，与结果显示格式独立。
`cli_params_invalid` 在连接 UE 之前返回，保留输入来源、JSON 解码原因、行列与字符偏移；
文件读取和编码失败也保留路径及原因，不回显参数正文。按诊断修正输入，不更换连接。
Windows 使用已安装的 `.exe` 入口；复杂多行 JSON 可从 stdin 或文件传入，避免 `.cmd` 等
包装器改变引号。例如已有参数文本可直接送入 `--params-stdin`：

```powershell
'{"intent":"editor runtime inspect"}' | ueagentinterfacecmd exec query.command.search --params-stdin
```

stdout 默认使用 `compact` 展示公开 Result 的 `ok`、`payload`、`error`。Level Actor 的
`content_graph.compound` 的 `items` 段默认显示原生对象引用，并省略可由该引用定位的自动生成 managed ID。
在 `items` 单节显式选择 `options.fields`，或读取 SDK 的 `Result.payload`、CLI 的 JSON 或报告，可取得原有身份字段。
有附加公开诊断时，stdout 与报告还保留顶层 `diagnostics` 数组；没有时省略该字段。
SDK 的 `Result.diagnostics` 始终可读，默认是空列表。诊断完整传递，不参与业务 payload
的字段过滤，其存在不改变 `ok` 或业务终态。

显示规则：

- 对象用缩进 `key: value`；标量列表为 `name[N]:` 后接制表符分隔的值。
- 字段一致、值均为标量的记录列表用 `name[N]{列名…}:` 表头和 TSV 行，列名只写一次；`N` 是条目数。
- 不规则或含嵌套值的列表保留逐项结构，不强制制表、不裁剪字段。
- 空对象、空数组、空字符串分别为 `{}`、`[]`、`""`。数字、布尔和 `null` 保留类型；
  有歧义的字符串、特殊键名及含换行/制表符的值用 JSON 引号与转义，其余文本是字符串。

例如以下两列之间使用实际制表符：

```text
ok: true
payload:
  assets[2]{name	class_path}:
    Cube	/Script/Engine.StaticMesh
    Sphere	/Script/Engine.StaticMesh
error: null
```

CLI 的 stdin、stdout、stderr 和报告文件统一使用 UTF-8，不继承 Windows ANSI 编码；
管道输入和结果解码均按 UTF-8 处理。此设置仅作用于 CLI 进程。
这是 CLI 阅读格式，不作为 YAML/TOML 交换协议。程序解析 stdout 时使用 `--format json`，
可放在子命令前或子命令参数中。`--report <path>` 始终保存同一公开 Result 的完整 JSON，
不受 stdout 格式影响，不生成第二种业务报告：

```powershell
ueagentinterfacecmd exec query.command.search --params-json '{"intent":"material"}' --format json
ueagentinterfacecmd exec editor.session --report session.json
```

未取得服务端 Result 的本地用法、连接、序列化或协议错误，会按选定格式向 stderr 返回错误码和
具体原因，`--report` 同样保留该失败；退出码不变。报告写入失败时保留已输出的指令结果，不能
据此重放写操作。成功的收据调用不代表操作成功，应继续检查其业务终态和错误码。

Python SDK 的 `Result`、字典/列表和传输协议 JSON 不经过此显示层，原有程序处理方式保持不变。

正常安装后直接使用 `ueagentinterfacecmd`，无需激活环境。`uai-cli` 仅保留为独立环境内的兼容别名。
尚未继承新 PATH 的宿主可使用用户 bin 中的完整路径，或 `python.exe UeAgentInterfaceCMD/tools/sdk_environment.py cli exec ...`。
经环境工具转交全局选项时使用 `cli -- --project <路径> exec ...`。
Windows 使用原生 `.exe`，避免同名 `.cmd` 包装器改变 JSON 引号；其他系统使用对应 Python 可执行文件。
需要连续处理 workspace、operation 或 artifact handle 时使用 SDK。

### Parameter schemas

选中的命令还需确认参数形状时，使用本地 `describe`，不连接 Editor：

```powershell
ueagentinterfacecmd describe animation.sequence.pose.sample
ueagentinterfacecmd describe animation.sequence.pose.sample --parameter input --pointer /properties/time_point
```

不指定 `--variant` / `--parameter` 时只列名称、类型、必填/可空、结构是否可用及已注册的 `variants`；
`--variant <variant_id>` 返回所选分支的完整 request schema、参数/结果说明和最小示例，
再加 `--parameter` 只返回该分支中所选参数的 schema。没有 variant 的命令仍按基础参数合同查询。
单独指定 `--parameter` 返回基础参数的完整 schema，
`--pointer` 可缩到所需部分。SDK 对应 `uai.describe_command(command_id, parameter="input", pointer="/properties/time_point")`，
返回普通字典；SDK 同样支持 `variant="<variant_id>"`。结构来自同一正式 manifest，包含嵌套字段、必填列表、固定值、枚举和约束；
多分支参数保留备选形状，不代表跨参数组合都成立。没有结构时明确返回 `schema_available: false`。
更新插件合同后按既有 manifest/binding 流程刷新 SDK；此入口不执行命令，也不另行校验业务输入。
输入合同错误的 `diagnostic.expected` 保留该 `keyword` 的实际要求，包括固定值、枚举、类型和边界。

稳定退出码：

| 退出码 | 含义 |
|---:|---|
| `0` | command 成功，或 connection probe 成功 |
| `2` | CLI 用法、参数或配置错误 |
| `3` | Transport/连接失败 |
| `4` | 序列化或协议错误 |
| `5` | 服务端已返回 command failure Result |

## 静态 binding 生成

在发行包的 `UeAgentInterfaceCMD` 目录中执行下方命令。如果插件已复制到项目的 `Plugins` 中，请把清单路径换成实际插件路径。静态 binding 的唯一输入是 C++ `FUeAgentImmutableCommandRegistry` 经
`FUeAgentActiveCommandManifest` 导出的正式 manifest：

```powershell
python tools/uai_binding/generate_bindings.py `
  --manifest ../UeAgentInterface/Resources/UaiCommandManifest.json `
  --output-root cli/uai
```

generator 不扫描 C++ 源码、Markdown、旧 CommandSpec 或 Python registry，也不按
command 前缀猜测 handler。该命令从指定 manifest 显式重建 `.py` 与 `.pyi`。

## 当前验证边界

本地 E0/E1 已证明公开导入、Connection、Transport/Protocol 分层、单次 command
转发、静态 binding、CLI 同链路和无损 Result/Error 合同。E3 已使用运行中的 C++
UAI 服务验证：SDK 命名 Query 与 CLI 调用共用同一真实 command edge；
Read/Export E3 验证了公开 Query 通过 exact
QueryDescriptor 到达 production provider，semantic Export 消费同一次真实 C4
snapshot，经 C5 生成 workspace 并由 C8F 发布；旧 `/api/uai/reference` 与
`/api/uai/export` route 不再是 active 或 fallback 入口。尚未进入 manifest 的旧
能力不属于公开 SDK。
