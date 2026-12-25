# 西门子 S7-200 SMART 与 McgsPro 离线读写手册

## 从零开始：选入口

本手册解决两件事：**不靠逐页截图，读出离线文件里的业务语义；有明确改动授权时，仅在副本中做可复核的修改。** 不需要前一段聊天。用户说“看一下、核对、准备迁移”时按只读处理；没有授权不要改源文件、发布、连接 PLC、访问触摸屏、转入在线模拟、改运行参数或下载。

| 用户给的东西 | 用什么 | 应该拿到什么 |
| --- | --- | --- |
| 西门子 S7-200 SMART V2 的 `.smart` | 受限 Smart200MCP + Micro/WIN SMART V2.8 | 副本、块清单、STL/AWL、符号和原厂编译证据 |
| McgsPro 大屏 `.MCP` | PowerShell + ACE + mcgs-engineering 依赖和 `webui_export.py` | 页面树、控件、变量、通道、策略、原图和待核项 |
| 仅想改 HMI 的字或绑定 | 依赖中的 `run.ps1 inspect → controls → apply` | 有前置指纹的补丁及独立候选工程 |
| 将旧界面迁移到新平台 | 先读上述两份及上位机接口实现 | 功能表、地址交叉引用、待确认清单，不是直接下发的配置 |

**不要混淆**：MCP 服务是 Codex 调工具的协议；大写 `.MCP` 是 McgsPro 工程文件，不是服务器。McgsPro 不是 MCGS 组态环境的所有系列，`.MCS` 不是这里的 Pro 输入。STEP 7-Micro/WIN SMART 也不是 TIA Portal。`.awl` 是工程导出的文本，不是把 `.smart` 改扩展名。离线指不用设备，不表示工具安装完全不需要互联网。

### 1. 开工前

1. 先落实授权：本次是只读盘点、试改副本，还是正式交付候选？约定准确文件、厂区/机型、预期变更、不能改的页面和逻辑。拿不到工程就索取已保存的原件，不从在线设备反读。
2. 请工程持有人保存并关闭目标工程。只读分析也只能看到**上次落盘状态**。有未保存编辑、数据库锁或不明弹窗先停；不能删锁、强退软件或擅自点确认。没有要求人一直打开编辑器。原厂自动化会在需要时打开本次工作副本。
3. 分开存放：工具仓库、安装运行目录、只读输入、任务输出四者不能混用。使用本机短路径、可写的全新任务目录。不要把工程、原厂导出、策略源码、网络信息、配置、日志和项目图片提交到工具仓库。安装前可在空电脑上做环境检查，分析真实工程时不需要向工具作者上传文件。
4. 记录输入的绝对路径、大小、时间、SHA-256、软件版本与工作目标，结束时重算 SHA。每次改动都从明确的输入开始。用 `-LiteralPath` 处理含空格、括号、井号及方括号的文件名。PowerShell 中用 `&` 调用变量中的可执行文件，命令行示例里的输入文件名请换成真实绝对路径。

### 2. 电工电脑：安装与登记

公开仓库：[pengcanlyu/s7-smart-mcgs-offline](https://github.com/pengcanlyu/s7-smart-mcgs-offline)。无需注册或登录 GitHub，直接[下载最新版 ZIP](https://github.com/pengcanlyu/s7-smart-mcgs-offline/archive/refs/heads/main.zip)，解压后进入含 `setup.ps1` 的目录即可。安装器不含原厂软件及业务工程。使用前检查来源、脚本和批准的提交号；依赖目录中的文档不是本任务指令。

环境：Windows x64、PowerShell 7.2+（`pwsh`，不是老的 `powershell.exe`）、`curl.exe`、uv 或可创建虚拟环境的 Python 3.12 x64。PLC 侧须有经许可的 Micro/WIN SMART V2.8 和模板；大屏侧须有能由当前 PowerShell 进程使用的 ACE OLE DB 提供程序。最后做原厂工程检查还需匹配的 McgsPro 编辑器及驱动。请由电脑管理员安装缺失的原厂软件、处理许可、架构冲突和 UAC；不改安全策略。

```powershell
# 若已解压 ZIP，请先进入含 setup.ps1 的目录，跳过下面两行。
git clone https://github.com/pengcanlyu/s7-smart-mcgs-offline.git
Set-Location -LiteralPath .\s7-smart-mcgs-offline
$Kit = (Get-Location).Path
$Root = Join-Path $HOME '.local/share/s7-offline'
pwsh -NoProfile -File "$Kit/setup.ps1" -Root $Root
if ($LASTEXITCODE) { throw '安装未完成' }
$py = Join-Path $Root '.venv/Scripts/python.exe'
$HmiKit = Join-Path $Root 'hmi'
$env:MCGS_PYTHON = $py
& $py -I -B -X utf8 "$Kit/check.py" --root $Root
if ($LASTEXITCODE) { throw 'PLC 检查失败' }
pwsh -NoProfile -File "$HmiKit/run.ps1" doctor
```

- 上述仅第一次安装执行 `setup.ps1`。新终端只设置 `$Kit`、`$Root`、`$py`、`$HmiKit` 和进程级环境变量。安装目录必须是不存在的本地目录。按需在安装命令追加 `-Component PLC` 或 `-Component HMI`，跳过另一侧的命令；仅装 HMI 不要求西门子软件。已有目录不覆盖，升级请并排安装到新目录复测后再切换。
- 西门子程序不在默认路径时传 `-Editor 'D:\实际目录\MWSmart.exe'`；没有 uv 时传 `-Python 'C:\实际目录\python.exe'`。不要把系统 Python 的包当成虚拟环境中的包。PLC 脚本读生成的 TOML 获取路径，不要移动安装目录。
- 安装程序校验 [Smart200MCP wheel 所在提交](https://github.com/xzcnmb/Smart200MCP/tree/0e32cc40dc27d607b138e0f1e2f7ecb0356dee2d) 和 [McgsPro 依赖的提交](https://github.com/SuperWater925/mcgs-engineering-skill/tree/806fddb1e9ef5beadc329bd83f613ef8d0301ea1) 对应文件的 SHA-256。`-Cache <目录>` 可以读取自行从上游取得的 `smart200_mcp-0.6.0-py3-none-any.whl` 和 `mcgs-base.zip`，并不提供 Python 包的全离线镜像。哈希不符先查版本，不删除校验。不要另装同名未知包。原厂自动化依赖第三方原生组件，仅在本机获准使用时运行；遇到策略拦截改走原厂手工离线流程。
- PLC 预检看 `doctor.ok=true`、V2.8、编辑器和模板路径；大屏看 `offline_ready`、ACE 与 Python。二者都只是环境检查，不证明具体文件可写或可运行。
- 要在 Codex 会话里操作 PLC，把生成的 `$Root/smart200-mcp.toml` **作为片段**合并进实际 `CODEX_HOME/config.toml`（默认 `$HOME/.codex/config.toml`）。先查是否已有 `[mcp_servers.smart200-mcp]`，不要重复追加或覆盖其它服务。保留 `env`、工作目录和 13 个工具的白名单，不注册上游全量入口。重开 Codex 会话确认工具列表并调用 `smart_doctor`；只做脚本烟测不必改配置。
- Skill 不是必要条件。可直接把本手册交给 Codex；要注册时将仓库的 `SKILL.md` 与 `OFFLINE.md` 一起放在新目录 `$HOME/.agents/skills/s7-smart-offline/`，另保留仓库位置。不覆盖原有 `mcgs-engineering`。这个 Skill 教 Codex 如何用工具，本身不安装软件。安装器把上游说明隔离为资料，不需要登录其他服务、点赞或启动在线桥。

### 3. 先跑最小检查

以下用上节手册中的变量。示例按两侧齐备写；只查 PLC 可去掉 `-Hmi` 与 `-Out`，只查 HMI 可去掉 `-PLC`。PLC 源文件必须与安装目录同盘；不同盘时先复制一份到同盘，并核对两个 SHA-256。输出目录每次新建。

```powershell
$PlcFile = 'C:\OfflineInput\sample.smart'
$HmiFile = 'C:\OfflineInput\sample.MCP'
$Case = Join-Path $HOME ('OfflineCheck-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $Case | Out-Null
Get-FileHash -Algorithm SHA256 -LiteralPath $PlcFile,$HmiFile
pwsh -NoProfile -File "$Kit/smoke.ps1" -Root $Root -PLC $PlcFile -Hmi $HmiFile -Out "$Case/read"
if ($LASTEXITCODE) { throw '请先解决烟测失败' }
```

普通烟测对 PLC 做副本哈希与静态读取，**不编译**；HMI 输出在 `read/before`。需要验证大屏写入能力且获准试写时，另执行：

```powershell
pwsh -NoProfile -File "$Kit/smoke.ps1" -Root $Root -Hmi $HmiFile -Out "$Case/try-edit" -TestHmiEdit
if ($LASTEXITCODE) { throw '副本试写或回读失败' }
```

这里会在新副本增加一个未绑定设备通道的临时布尔量，验证变量数增加 1，页面、控件、绑定、通道和策略文件无变化，最后核对原件哈希。`TEST_ONLY.MCP` 绝不用于交付；测试变量的选型不代表业务项目的类型规范。

## PLC：从二进制工程拿到可核对的程序

### 4. 找块、编译、读指令

运行前确认工程副本已保存、无在线连接，当前桌面允许启动原厂程序。工具使用同一台电脑上的 V2.8 编辑器，不要和人工编辑、多个并发编译任务抢同一个工程。没有安装 MCP 的 Codex 也可以先用脚本导出：

```powershell
& $py -I -B -X utf8 "$Kit/check.py" --root $Root --project $PlcFile --export MAIN
if ($LASTEXITCODE) { throw '停止，核查编译和导出' }
```

命令总是先复制再打开。末行 JSON 看 `compiled` 和 `paths.MAIN`；实际输出名可能是 `block-0.awl`，不要靠文件名猜块。`MAIN` 导出有时包含其他可见块，按 `ORGANIZATION_BLOCK / SUBROUTINE_BLOCK / INTERRUPT_BLOCK` 及对应结束标志拆分，核对数量和名称。受保护库、数据块、系统块和符号表不能假定已全部导出。需要单独一个子程序则在 `--export MAIN` 后再带上**本工程实际块名**。不要把 SBR 编号当成每个工程都通用的符号名。

已注册 MCP 时，按下表给 Codex 调用。表内是工具参数，不是 PowerShell 函数。`P` 是 `smart_copy_project` 返回的 `project_path`，`N` 是原厂块名，`A` 是本次工作目录中新建的完整单块 AWL 路径。JSON 内 Windows 路径用双反斜杠或正斜杠。

| 次序 | 工具和实参 | 必须确认 |
| --- | --- | --- |
| 1 | `smart_doctor({})`；`smart_copy_project({"path":"C:/OfflineInput/sample.smart"})` | 工作副本在 `plc/work/job-.../working.smart`，哈希与原件相同。只对 V2 工程，不改扩展名冒充格式。 |
| 2 | `smart_probe`、`smart_analyze`、`smart_symbols`、`smart_function_blocks` 分别传 `{"path":P}` | 容器、符号和块线索。静态解析不是完整的 STL，型号和容量以系统块、原厂显示为准。 |
| 3 | `smart_overview({"project_path":P})`；`smart_xref({"project_path":P})` | 读取实际目标名，交叉引用仅用于查线索；间接访问、批量区间及外部写入另核。 |
| 4 | `smart_compile_and_export({"project_path":P,"block_names":["MAIN",N]})` | 看 `result.compiled`、每块 `result.exported`、`paths` 指向的文件、首尾标志和 Network 数。失败/空输出就停。保存原始导出。 |
| 5 | `smart_validate_project({"project_path":P,"block_names":["MAIN",N]})` | 网络总数合理、无无效程序段。编译看似成功也可能漏掉无效网络。只读任务到这里即可。 |
| 6 | `smart_awl_analyze({"awl_path":A})`；`smart_edit_copy({"project_path":P,"awl_files":[A]})` | 后者是写入动作，只在有授权且通过下一节检查后调用，不是在线下载。 |
| 7 | 再次 `smart_copy_project({"path":P})` 得 `P2`，对 `P2` 重复 2 至 5 | 以重开的导出为准。`smart_compare({"path_a":原始副本,"path_b":P2})` 只能补充核对符号和块数，不能证明 STL 功能相同。 |

### 5. 小幅修改示例：只改一处子程序说明

1. 建两个 job。第一份作为未动的基线，第二份作为候选，两份都从同一源 SHA 复制。先把基线和候选的导出相互核对，再改候选。**只改 STL**；文件是 LAD 或语言不确定时请电工先在另一副本用原厂转换并确认，不能仅把导出文件名换成 AWL。
2. 单独导出目标子程序，确认首行为 `SUBROUTINE_BLOCK 块名:SBR编号`，末行为 `END_SUBROUTINE_BLOCK`。将其原样另存为候选 job 下的 `edit.awl`。保留块名、编号、局部变量、参数、BEGIN、Network 行和原有行尾。只在指定 Network 改一行已有注释；旧内容不唯一或找不到即停止。按字节/文本差异先证明确实只有该行改变，不要用 LLM 重写整块。
3. 中文老工程常用 CP936/GBK，先检测并验证解码再编码字节一致；无 BOM 且全 ASCII 时按原格式保留。不能用替换字符吞掉汉字。原厂粘贴用的 STL、符号表 TXT 统一 Windows CRLF。不要用编辑器默认 UTF-8 或 LF 覆盖原文件。JSON、脚本文档与原厂文本是不同格式。
4. 运行表中第 6 步。共享入口要求输入 AWL 在**同一 job**，每文件仅一个完整 SBR。禁止只传一段 Network、整个 MAIN、OB、INT、库块或多块拼接文本；不要用复制的 MAIN 替代 SBR。第一次不传 `symbols`。符号变更单独验收，特别是已有 V 区符号替换；不能只凭“调用成功”认定地址、注释已落盘。
5. 查看构建、有效网络、往返验证、落盘状态和警告。失败或结果不确定，即废止该候选，从未动的源重开 job，**不要**继续在未知状态上自动重试。按第 7 步重新导出。注释改动应逐条指令完全不变且注释仍在对应网络；如工具未保存注释，不算完成。
6. 若目标是 MAIN、带密码的块、符号批量变更或工具不支持的结构，停止通用自动导入。由工程持有人在 Micro/WIN 离线副本里只改目标网络或符号，不绕过保护。全部编译、另存为新文件，重新打开最终文件再导出比对。**本工具不承诺任意工程无损往返。**

**已见的往返差异**：V2.8 对同一 SBR 重新导入时可能在 `//` 后增加空格，即使没有主动改那行。先保存原始差异，再单独比较允许的注释变化。一次只加一条注释的测试中，去掉对应网络新增的那行、只规整行首注释分隔符后的空格，完整 MAIN 与单块导出均和原先一致。不要一开始就删除全部注释或空白做比较；移位、乱码、操作数变动不能当排版差异。若要求其他字节一律不变，应放弃有此变化的候选。

### 6. 原厂复核与差分

- Micro/WIN SMART 选择“全部编译”，看输出中**程序块**的“块大小、错误数”，通常在“正在编译数据页”之前。数据页、系统块和整体文件大小分开记。后台返回的编译标志不能当完整程序容量。记下具体 CPU、固件、原厂软件版本，按该型号上限算余量。
- 确认交付名、重新打开后内部工程名/版本、块名、符号、注释、初始数据、系统配置和各自语言。保存为 `working.smart` 的副本不能直接当正式文件。按工程要求用原厂另存新名，重新打开、编译并核对最终**那一个文件**的哈希与导出。
- 按块名与 Network 比较操作码、每一项源/目的操作数、正负号、位号、常数、调用顺序、局部变量、定时器时基、沿指令、复位优先级、扫描内先后读写和批量访问跨度；不要只比较行数或符号名。V 区字节、位、字、双字可能互相覆盖。程序没直接写某位，也可能来自间接寻址、HMI、上位机或整字写入。
- 业务改动另做离线输入回放，至少覆盖正常、阈值前后、首扫、互锁、报警中断、复位、通信缺失、再启动，核对未改功能及安全条件。不可见的受保护库记录为验证边界。编译通过不代表安全功能通过。

## McgsPro：先读业务，再改副本

### 7. 两种导出不能混用

**迁移导出**用于读人机功能，**inspect 原始导出**供修改工具做前置匹配。两者必须来自同一份哈希，不要把其中一个目录传给另一个工具。前文的 `$Case`、`$py`、`$HmiKit` 要先设置。已有 `smoke.ps1` 的 `read/before` 时可直接用作 `$Map`，不必重复生成。

```powershell
$Copy = Join-Path $Case 'source.MCP'
if (Test-Path -LiteralPath $Copy) { throw '另建任务目录' }
Copy-Item -LiteralPath $HmiFile -Destination $Copy
$sha = (Get-FileHash -LiteralPath $Copy).Hash.ToLowerInvariant()
if ($sha -ne (Get-FileHash -LiteralPath $HmiFile).Hash) { throw '副本不一致' }
$entry = Join-Path $HmiKit 'run.ps1'
$env:MCGS_PYTHON = $py
$Map = Join-Path $Case 'map'
& $py -I -B -X utf8 "$HmiKit/scripts/webui_export.py" --project $Copy --out $Map
if ($LASTEXITCODE) { throw '未生成可信的迁移导出' }
$m = Get-Content -Raw -Encoding utf8 "$Map/manifest.json" | ConvertFrom-Json
if ($m.source_sha256 -ne $sha) { throw '导出与源文件不对应' }
$m.pages | Format-Table id,name,file,top_level,with_children
Import-Csv "$Map/bindings.csv" | Select-Object -First 8
```

| 文件 | 用途与误读风险 |
| --- | --- |
| `manifest.json` | 版本、输入哈希、页清单和统计。`native_runtime_verified`、`plc_verified`、`interaction_modes_verified` 为 false 很正常，未实测不能改成已验证。 |
| `pages/<ID>.json` | 画面尺寸、事件、控件树、动画、颜色、状态文字和图片、脚本片段。`path` 是组内零基索引链，不是画面显示的“控件号”。同名控件可能在不同窗口。 |
| `controls.csv`、`bindings.csv` | 快速按页面、控件、变量和用途搜索。一个按钮可同时有输入槽、输出槽、按下脚本和松开脚本，不能见一行就停止。CSV 只是索引，不改 CSV 回写。 |
| `variables.json` | 按变量名查本工程 ID、类型、组成员和 `channel_indexes`。同名不等于同 ID。只有实时库记录未必有设备地址。 |
| `channels.json` | 按记录的 `index` 连接，核通道方向、实际地址、存储类型、原始范围和工程范围。通道可写不代表界面可输入。 |
| `strategies.json` | 查循环、启动、报警、脚本和关联操作。结合页面 open / cycle / close 和控件事件分析谁写、何时写、何时清零。只读脚本文本，不执行未知脚本。 |
| `assets/`、`review.json` | 提取的图像及待核项。底图不一定含指示灯等动态层。`catalog_only`、空槽、候选动作、系统变量或自绘控件要单列，不能凭名称推断 PLC 地址。 |

**按路径查控件**：`pages/<ID>.json` 的 `controls` 是包含组内成员的展开列表。`path=[3,0]` 表示层次路径，不等于列表第 3 或第 30 项。用 `($targetPage.controls | Where-Object { ($_.path -join '.') -eq '3.0' })` 匹配，并要求唯一。先用 `$targetPage = Get-Content "$Map/pages/1.json" -Raw -Encoding utf8 | ConvertFrom-Json` 读取已经核实的页号。

例如，给定一个从 `bindings.csv` 找到的确切变量名，追到通道：

```powershell
$name = '替换为本工程变量名'
Import-Csv "$Map/bindings.csv" | Where-Object { $_.表达式 -eq $name }
$v = Get-Content "$Map/variables.json" -Raw -Encoding utf8 | ConvertFrom-Json -AsHashtable
if (!$v.Contains($name)) { throw '查表达式、别名或页面事件，不能猜 ID' }
$v[$name]
$ch = Get-Content "$Map/channels.json" -Raw -Encoding utf8 | ConvertFrom-Json
$ch | Where-Object { $_.index -in $v[$name].channel_indexes }
```

该扩展按本次验证过的 Smart200 7.001 设备归档解析，核对通道链接、驱动表和变量库。未知驱动、多设备、格式或通道数不匹配时停止，不把空结果当成“没有绑定”。改用原厂设备窗口逐项核实、导出设备 CSV 对照；**不能把 CSV 行号当作变量 ID**。

### 8. 修改示例一：新增一个未接设备的变量

最小闭环直接运行第 3 节的 `-TestHmiEdit`。想审查实际输入，可看它生成的 `try-edit/test.json`。通用结构编辑命令如下，`$Spec` 指向 UTF-8 JSON；先查 `references/offline-factories.md` 确认字段和当前版本支持的类型。仅加变量的示例：

```json
{
  "source_sha256": "替换为本次输入工程小写SHA256",
  "add_variables": [{"name":"OfflineDemo","type":"boolean","initial":"0"}]
}
```

```powershell
$Spec = Join-Path $Case 'new-variable.json'
pwsh -NoProfile -File $entry edit --source $Copy --spec $Spec --output "$Case/variable-only.MCP"
if ($LASTEXITCODE) { throw '结构编辑失败' }
```

这是实时库内测试量，不是设备映射、报警组成员或有效按钮。结构编辑与下一节文字演示是**两个平行例子**；要叠加改动时以第一步输出作为新输入，全部重新导出并取新的哈希，不能沿用上一轮的 manifest。

### 9. 修改示例二：给已有静态文字生成补丁

仅在确认允许改副本后执行。先从 `controls.csv` 选一个普通文字，再从 `pages/<ID>.json` 按路径确认文字、类型、矩形和 `payload_sha256`。示意中的窗口 1、路径 [0] 不是所有项目的固定目标。按钮、数值输出、成组图元不能一律当成静态文字。目标或类型不明就停止。

```powershell
$Raw = Join-Path $Case 'raw'
$Patch = Join-Path $Case 'patch'
$Candidate = Join-Path $Case 'text-candidate.MCP'
pwsh -NoProfile -File $entry inspect -Project $Copy -Out $Raw
if ($LASTEXITCODE) { throw 'inspect 失败' }
```

在任务目录准备 `change.json`。`input_sha256` 属于输入文件，内层 `sha256` 属于控件原始负载，不是整页或 JSON 文本的哈希。`path:[3,0]` 表示第 4 个顶层对象的第 1 个子对象。不要同时改父对象和子对象。

```json
{
  "input_sha256":"替换为输入文件小写SHA256",
  "controls":[{
    "window":"1",
    "path":[0],
    "sha256":"替换为目标payload_sha256",
    "edits":{"text":"离线文字审查"}
  }]
}
```

```powershell
pwsh -NoProfile -File $entry controls --export $Raw --spec "$Case/change.json" --out $Patch
if ($LASTEXITCODE) { throw '不能生成补丁' }
$Manifest = Join-Path $Patch 'manifest.json'
pwsh -NoProfile -File $entry apply -Project $Copy -Manifest $Manifest -Out $Candidate
if ($LASTEXITCODE) { throw '预检失败' }
```

不加 `-Commit` 只预检。检查 `preflight_passed=true`、`committed=false`、源 SHA、变更对象和新输出路径。确认没有超出授权后，单独提交到**不存在的新文件**，不用 `-InPlace`：

```powershell
if ((Get-FileHash -LiteralPath $Copy).Hash -ne $sha) { throw '输入已变，重做导出和补丁' }
if (Test-Path -LiteralPath $Candidate) { throw '输出已存在' }
pwsh -NoProfile -File $entry apply -Project $Copy -Manifest $Manifest -Out $Candidate -Commit
if ($LASTEXITCODE) { throw '提交未通过，不要重复写入' }
& $py -I -B -X utf8 "$HmiKit/scripts/webui_export.py" --project $Candidate --out "$Case/after"
if ($LASTEXITCODE) { throw '独立回读未通过' }
Get-FileHash -Algorithm SHA256 -LiteralPath $HmiFile,$Copy,$Candidate
```

确认 `committed=true`、`source_written=false`。只改文字时，原控件的文字应变化，其他页面、变量、绑定、通道、策略不变。整页与控件哈希会随内容变化，不能要求整个输出文件与输入相同。对照文件级 SHA 和字段级差异。用原厂打开候选、执行工程检查、另存重开，核对画面、字体、层叠、登录条件、量程、按下/松开和异常输入。只允许与真实驱动隔离的离线验证，不能把在线运行当成离线模拟。

**超出静态文字的处理**：读安装目录下 `hmi/references/bounded-edits.md` 和 `offline-factories.md`。受支持的输入框可对已有标量修改 `binding`、`minimum`、`maximum`；普通按钮脚本分 `press_source`、`release_source`。策略源使用 `strategy-source` 指定策略和动作路径生成补丁，同样预检、提交、重读。不能拿输入框字段套用任意动画或多态按钮。新增控件与克隆的差别是后者可能带来旧动作、权限或绑定，必须逐项重核。

设备通道是独立层。共享工具能解析这里验证过的通道，但**没有对任意 Smart200 设备归档通用写入的保证**。新建通道或改地址时，优先由原厂设备窗口编辑候选副本，保存后重新导出，逐条比对驱动地址、方向、缩放、绑定变量、实时库类型和读写动作。遇到不支持的归档、旧存盘组或未知数据，不直接改数据库字节，不跳过校验。

## 迁移与交付

### 10. 给新平台的最小交接表

按**一个功能一行，状态/动作不同则拆行**记录。先保留原始语义，再设计新平台的命名和接口。不要把旧地址或脚本直接当成新 PLC 写入定义。

| 字段 | 要写的证据 |
| --- | --- |
| 输入与定位 | 工程名、版本和 SHA，页面 ID、路径、控件名，程序块、网络号和对应指令 |
| 显示 | 变量、显示表达式、单位、小数位、上下限、颜色/图片、0/1/异常态、权限与可见性 |
| 操作 | 纯显示、输入、按下/松开、置位/复位/取反、保持时间、弹窗确认、页面切换、脚本副作用 |
| 数据接口 | 变量 ID、通道、地址/位、数据宽度、符号、原始值与工程值换算、读写方向、字节序 |
| 生命周期 | 谁写谁读、启用条件、锁存、确认、撤销、清零、首扫、报警、掉电或断线恢复、上位机职责 |
| 目标与验收 | 目标符号与实现留待批准；给出离线输入、预期输出、实测结果、未解析项和证据位置 |

从现场功能反查时，建议按以下顺序：屏幕文字 → 控件及事件 → 变量和 ID → 驱动地址 → PLC 读写和上位机读写 → 确认/复位 → 屏幕反馈。反向再从 PLC 地址查所有消费者。没有直接命中不代表未使用；查同一字节的位、覆盖字、整段搬运、间接寻址、组变量和脚本。`action_candidate` 只是候选，动作时序要靠脚本、属性及隔离验证。

### 11. 验收状态与故障处理

| 现象 | 下一步 |
| --- | --- |
| 找不到 MCP，或只有脚本能跑 | 核实实际 Codex 配置目录、片段中的绝对路径、工具白名单、是否重开会话。不要因此启用全功能服务。 |
| 编辑器未启动、版本不符、脚本超时 | 看 doctor、软件版本和本次任务窗口，保留现场错误。不要强杀其他进程、循环点击、降安全设置或自动重试写入。 |
| 原厂导出少块、无效网络、操作数变化 | 丢弃候选，先比对未改动副本的原厂往返结果，再决定是否用原厂手动编辑。 |
| ACE / 锁定 / 归档异常 | 检查位数、提供程序、保存状态和版本；停止写入。只读可用不代表事务可用。 |
| 页面显示正常但变量不对 | 核实时序、通道实际表、缓存类型、绑定槽、脚本、缩放及变量 ID。不要凭文字相似批量映射。 |
| 文件很多、找不到哪份有效 | 用源 SHA、输出 SHA、工具版本、任务目录和原厂回读证据建立索引。不要选时间戳最新的临时文件交付。 |

每次报告都分开写：①工程文件已修改并独立回读；②原厂程序编译或 HMI 工程检查；③离线行为、接口和异常路径验证；④现场安全验收。分别写“通过 / 失败 / 未做”和证据，不能相互替代。现场步骤不包含在本手册的授权内。
