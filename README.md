# 区域综合能源低碳规划评估 Agent · v0.5.0

可运行的单节点电热规划原型：根据负荷、预算、场地与运行排放约束，比较有限的光伏、储能、热泵、燃气锅炉组合。单个 Agent 编排确定性工具，SciPy/HiGHS 求解运行，独立算术检查复核结果，中文 Streamlit 界面与 CLI 共用同一流程。

**合成演示入口采用合成演示数据。** 价格、排放因子、成本与设备参数都是演示假设，不代表当地现行值。结果只覆盖输入的评估期，不年化，也不称为全生命周期零碳或所有容量组合的全局最优。

比赛展示界面：`python -m streamlit run competition_app.py`。深蓝/青蓝主题，包含首页、问答工作台、优化结果、8760小时归档实验及证据详情，复用现有表单、会话状态与计算流程；默认入口 `app.py` 也进入同一控制台；旧版保留为 `legacy_app.py`。无新增依赖、无页面刷新自动模型调用。见[设计规范、组件接口和集成位置](docs/competition_ui.md)。

两项决策扩展现可在“优化结果”中独立加载并运行**24小时合成演示**：反事实三路径修复，以及三种配置×四个情景的最小最大后悔分析。先加载、确认，再真实求解；无需模型密钥，不改写当前项目。空授权给出中文提示，提交时重新装配受限工具表。见[操作、修复与验证](docs/decision_extension_demos.md)、[新计算报告与完整见证](docs/decision_demo_evidence/README.md)。

## 工程验收与本地观测

默认使用离线规则、合成数据、已归档证据与 MockTransport。确认工作树后，可在项目根目录运行以下命令。

```powershell
python -m pytest -q
python -m energy_agent.cli demo --seed 42 --hours 6 --output outputs/demo
git worktree add --detach ../rea-baseline 84540d45aebb98fad9a81553853e30292ece6d48
python -m energy_agent.cli eval --baseline ../rea-baseline --output outputs/eval
python -m energy_agent.cli eval --split dev --output outputs/eval-dev
python -m energy_agent.cli regret-bench --output outputs/regret-bench --repeats 2
$trace = Get-ChildItem outputs/demo/traces/*.jsonl | Select-Object -First 1
python -m energy_agent.cli trace --file $trace.FullName
$env:ENERGY_AGENT_TRACE_DIR = "outputs/demo/traces"
python -m streamlit run app.py
```

在侧栏打开“运行观测”查看阶段耗时、失败类型和评测对照。观察页刷新只读。使用新输出目录重跑评测或基准实验。可用 ENERGY_AGENT_CONTEXT_TOKENS 配置模型上下文窗口，默认 16000，另由工具调用预留输出额度。已确认事实超预算时请求在传输前停止。使用 context-artifact --run RESULT --ref REF 解析运行证据，或使用 agent-dialog --action history --request-id ID --output DIR --ref REF 从会话基准快照读取摘要。

情景实验默认使用相同的 24 小时合成矩阵；全年验证须显式增加 --annual。正式情景请求可设置 workers、solver_threads、single_solve_seconds 和 total_seconds。默认串行。可在固定请求的输出目录创建 cancel 标志文件停止批次；CLI 也可用 Ctrl+C。已完成的独立校验结果保留。

真实模型需要在环境中配置 LLM_BASE_URL、LLM_MODEL、LLM_API_KEY，并显式设置 ENERGY_AGENT_ENABLE_LLM=1。真实验收命令另需 --real-model，含重试最多 10 次。使用新的独立输出目录保存真实记录。

方法见[设计与 ADR](docs/reliable_agent_adr.md)，现场结果见[工程验收记录](docs/reliable_agent_acceptance.md)和[固定集评测](docs/reliable_agent_evidence/eval_fixed.md)。

## v0.5：决策问答工作台与统一展示

集成用户提供并审计修正的Claude前端草稿：65/35双栏问答工作台、移动单栏、真实五阶段快照、当前基准/结果及版本、修改与保留项、统一可比性判断。规划修改继续使用原助手；反事实与稳健决策入口只导航到受限授权表单，**尚未实现统一自由文本自动路由**。

反事实展示三条替代路径、可靠端点与搜索轨迹，保留原授权/显式采用及幂等；多情景展示动态成本/后悔热表、固定容量、近似/未知状态及下载。实验页可只读浏览真实24小时/8760小时归档，不能直接采用，不自动重算。算法、业务Schema、会话存储和原有离线流程保留，无新增运行依赖。

```bash
# Windows先 conda activate regional-energy；云端使用 .venv/bin/python
python -m streamlit run app.py
# 同一五页控制台的别名
python -m streamlit run competition_app.py
# 旧版界面回退
python -m streamlit run legacy_app.py
```

完整365项本地回归、真实1440×900/390×844浏览器与原报告下载验证见[验收记录](docs/v05_ui_validation.md)，[接口修正/集成/回退](docs/decision_workbench_ui.md)及[截图与证据](docs/v05_ui_evidence/README.md)。本轮付费模型请求0；Cloud域名和设置不变，需人工合并PR后核实公网更新，不把本地运行称为已部署。预览代码仅由独立dev_preview_app.py及环境门控加载，正式入口不导入虚构示例。

## v0.4.1：多情景最小最大后悔决策

在已确认的可行任务上，明确选择已有配置和研究情景；固定投资容量，逐情景重新优化运行并独立校验。在各情景的当前候选集最佳成本基础上计算后悔，比较每个配置的最坏后悔，保留并列、近似和待定状态。全年使用一致NPV目标（投资/维护/更换/残值），短期只比较评估期购能费，投资另列。不分配情景概率，不宣称全部未来或连续容量空间全局稳健最优。

比赛入口：**优化结果 → 多情景稳健决策**。选择配置/情景、确认权限与保持项后显式开始，显示真实成本和后悔热图、最坏情景、独立校验与JSON/CSV/中文报告下载。预设问题仅引导受限表单；没有自动采用配置，不改确认任务。刷新不计算，不调用付费模型；`ENERGY_AGENT_ENABLE_REGRET=0` 可独立关闭。原反事实修复、问答、全年优化及离线功能保留。

```bash
# Windows：先 conda activate regional-energy；云端用 .venv/bin/python 替换 python
python scripts/run_regret_cases.py --output outputs/my_regret
# 显式全年2×3矩阵；请使用新空目录
python scripts/run_regret_cases.py --output outputs/my_annual_regret --annual
# 同ID重放，不再调用求解器
python -m energy_agent.cli regret --request outputs/my_regret/synthetic_24h/request.json
python scripts/archive_regret_evidence.py --output docs/v041_evidence
python -m streamlit run competition_app.py
```

实际完成24小时3×4和8760小时2×3，共18个单元均optimal/gap=0且独立校验通过。全年是上海Q局部实测＋估算PV＋仿真供热＋人为经济参数的混合研究情景：本次有限候选中PV同时为基准最低NPV和最小最大后悔配置，没有刻意制造推荐变化。见[方法与契约](docs/regret_method.md)、[验证与限制](docs/regret_validation.md)、[完整矩阵/见证/截图](docs/v041_evidence/README.md)。成熟最小后悔准则的工程集成，不宣称理论原创。

## v0.4.0：反事实约束修复

在用户明确允许的范围内，分别搜索追加预算、放宽已有运行排放上限或增加购电功率上限恢复可行所需的调整。复用现有求解器，不重写MILP；保持全部负荷、供能服务、时段、候选/容量范围与其余输入。确认不可行后才自动进入搜索；超时无解不当作不可行，遇到不确定中点停止二分。基准绑定、调用/时间预算、完整轨迹、最后独立校验、JSON/中文报告与显式采用回执均保存。单路径条件边界不是唯一不可行原因，也不是理论原创性声明。

比赛页“优化结果”新增折叠入口；默认待执行，明确勾选权限和范围后点击搜索，只有“确认采用”才更新规划版本。可选中文问题入口为四个预设问句的离线路由，不改原对话机制、不自动请求模型。`ENERGY_AGENT_ENABLE_COUNTERFACTUAL=0` 可独立关闭功能。

```bash
# 项目根目录；使用新空输出目录，无模型密钥也可运行
python scripts/run_counterfactual_cases.py --output outputs/my_repairs
# 全年重算必须显式追加 --annual，普通页面/CI不运行它
python scripts/run_counterfactual_cases.py --output outputs/my_annual_repairs --annual
python -m streamlit run competition_app.py
```

Windows先 `conda activate regional-energy`；云端将 `python` 换为 `.venv/bin/python`。实际300项回归、三条24小时可行路径及8760小时容量修复证据见[验收记录](docs/counterfactual_validation.md)、[方法与接口](docs/counterfactual_method.md)、[报告与压缩逐时结果](docs/v04_evidence/README.md)。本轮真实付费模型请求0次；首轮全年可行未证明最优与复跑optimal证据分别保留。



## v0.3.2：准确修改、可比性与峰值稳健性

新增共用操作/完整单位解析：区分“增加到1200万元”和“增加200万元”，保留否定作用范围，拒绝kWh冒充kW，T/t统一按吨换算。预算、负荷、寿命与维护修改采用同一规则；无法可靠理解或方向矛盾时先澄清。模型提议仍须与本地授权一致，普通测试/CI不调用付费模型，本轮真实API请求0次。

报告、界面和对话统一核对前后时段、服务/负荷、排放口径与经济假设；经济参数变化标为敏感性比较，不把原始NPV差值写成同口径生命周期成本节省。界面先显示准备修改、保持项和比较口径，JSON/工具轨迹放折叠区。

已实际完成三组8760小时Q峰值处理假设实验，均optimal、间隙0、38项独立检查通过。只处理预声明的一个点，预算/容量边界/购电限制/供热与其他输入保持。三组容量与初投相同；成本与排放差值伴随电量减少，不能当作设备配置改善。原始文件未改，完整派生CSV和来源另存。Windows Python3.12 CI及实际状态见[本轮验收](docs/v032_validation.md)；AppTest不代表真实浏览器视觉验证。

```bash
# 离线，不需要API密钥；每次使用新的空输出目录
python -m energy_agent.cli peak-study --bundle examples/shanghai_2017 --spec configs/peak_sensitivity_v032.json --output outputs/my_peak_study --time-limit 120
python -m streamlit run app.py
```

云端使用`.venv/bin/python`；Windows使用已有Conda环境regional-energy。完整[修改契约/比较/复现说明](docs/changes_v032.md)、[中文实验报告](docs/v032_evidence/peak_report.md)、[机器结果](docs/v032_evidence/peak_study.json)、[派生数据及许可](examples/peak_sensitivity_v032/README.md)。本轮没有重新接入或调用真实模型；以下v0.3.1的10次是上一版本历史验收。

## v0.3.1：真实 DeepSeek 验收与可接续对话

本轮云端真实接口已完成 **10次请求、全部HTTP200**：连接、必要澄清、回答接续、全年实际重算、当前结果引用解释、不可行解释和经济参数修改均通过，达到上限后不再自动调用。普通测试和刷新不调用付费模型。源代码不含密钥，不按密钥前缀猜测有效性；实际验收见[完整记录](docs/v031_validation.md)。

新增持久多轮状态：保存原请求、待补字段、基准run_id/版本、确认条件和回答；支持恢复、取消、修订回答与显式重选基准。示例“预算少一点，供热不变”→询问幅度→“减少15%”，在原预算上乘0.85，保留热负荷和时段，生成新版本并优化。请求/回答/修订ID与文件锁保护重试，不重复扣减或发起并发重复调用。

通用修改契约区分“减少20%”与“降到原来的20%”，支持明确元/万元金额、分别修改电/热负荷、折现率、规划期、寿命及维护费；含糊、矛盾或未支持的句子先澄清。中文摘要展示变更、保持项、可行性/最优性、容量及初投/NPV/运行排放变化，数字来自确定性工具，不要求用户读JSON。详见[助手与复现命令](docs/conversation_v031.md)。

```powershell
# RUN替换为已确认电热result.json；先在本机安全配置.env（密钥不放命令行）
python -m energy_agent.cli agent-chat --run RUN --text "预算少一点，供热不变。" --request-id budget-001 --output outputs/my_dialog
python -m energy_agent.cli agent-dialog --action answer --request-id budget-001 --turn-id answer-001 --text "减少15%。" --output outputs/my_dialog
python -m energy_agent.cli agent-dialog --action status --request-id budget-001 --output outputs/my_dialog
python -m streamlit run app.py
```

云端使用`.venv/bin/python`。UI“全年规划与Agent”增加会话恢复、待补回答、修订、取消和重选基准；配置变更后重启应用。CLI/UI均沿用现有计算模型与离线功能。Q峰值/两个跳变及邻时诊断为只读，未覆盖原值，也未进行替代值敏感性求解。

以下v0.3/v0.2章节保留为原有功能说明；其中模型未验收描述为历史状态，当前结果以上述v0.3.1记录为准。

## v0.3：全年规划、容量优化与 DeepSeek Agent

已实际解析上海2017全年Q照明插座电量及同期NASA UTC资源，完成8760小时电侧与“Q实测＋物理仿真供热”研究案例。保留旧168小时离线演示、真实导入与有限候选模式。新增连续容量/逐时运行联合优化、20年NPV现金流（维护、更换、残值、零折现）、成本—运行排放有限扫描及受限模型动作。**混合研究情景，含异常告警与假设，不是实测全楼改造或工程投资结论**。

```bash
# 无需网络/密钥：原始许可输入、气象缓存及SHA校验随代码提供
.venv/bin/python -m energy_agent.cli annual-build --bundle examples/shanghai_2017 --retain-flagged-jumps --output outputs/annual_electric --run --time-limit 60
.venv/bin/python -m energy_agent.cli annual-build --bundle examples/shanghai_2017 --heat --retain-flagged-jumps --output outputs/annual_heat --run --time-limit 60
.venv/bin/python -m energy_agent.cli plan-study --task outputs/annual_heat/task.json --scans 3 --time-limit 120 --output outputs/study
```

每次使用新空目录；保留跳变的开关是明确接受原值的研究风险，没有删除/插补异常。UI新增“全年规划与Agent”：选择全年/快速运行、容量/有限候选，修改预算、容量边界、经济参数；显示配置、NPV、运行排放、取舍图及下载。快速168小时仅作有限候选运行检查，不计算全年NPV。

DeepSeek继续使用`energy_agent/llm.py`，从项目根`.env`或环境变量读取（不覆盖已有变量）。`.env.example`仅含非秘密默认值，密钥为空；请在本机安全填写。仅显式按钮/命令调用，普通刷新和测试不收费。模型输出经过工具白名单、schema、当前run_id与数字引用核对，数值来自优化工具；相对修改使用确认任务与稳定请求ID，重复提交不再次扣减预算。

v0.3交付时没有项目环境密钥，**当时真实模型请求0次**；v0.3.1已完成真实验收，本地模拟协议测试和确定性全年预算修改已验证，不能替代真实调用。配置后直接运行（RUN替换为上一命令输出的电热result.json）：

```bash
.venv/bin/python -m energy_agent.cli llm-acceptance --real-model --run RUN --output outputs/deepseek_acceptance --time-limit 60
.venv/bin/python -m energy_agent.cli agent-chat --run RUN --text "预算减少20%，供热要求保持不变。" --request-id budget20-001 --output outputs/chat
```

验收自身包含连接测试、结构化修改、重算/解释、澄清与不可行解释，最多10次请求含重试。没有有效配置时输出not_verified，不假装通过。重试沿用同一request-id；确实再次扣减才换新ID。

Windows Conda：

```powershell
conda activate regional-energy
python -m pip install -r requirements.txt
python -m pip install -e . --no-deps
python -m pytest -q
python -m energy_agent.cli annual-build --bundle examples/shanghai_2017 --heat --retain-flagged-jumps --output outputs/annual_heat --run --time-limit 60
python -m streamlit run app.py
```

云端使用`.venv/bin/python`，环境恢复为`bash scripts/setup.sh`。本轮没有增加依赖，仍使用固定版本锁。Windows旧168小时已由用户验证，本轮新增全年路径在Linux验收，尚未在Windows重测。

详细口径与证据：[全年/经济模型](docs/annual_planning.md)、[DeepSeek协议与限制](docs/deepseek_agent.md)、[实际验证](docs/v03_validation.md)、[全年原始输入及许可](examples/shanghai_2017/README.md)。后续v0.1/v0.2章节保留作旧模式说明；未启用economics的旧任务仍只报告其评估期。

## v0.2 第一阶段：真实数据电侧评估

保留原有电热合成演示与模型适配器，新增独立的“外部数据导入（电侧）”入口。已实际读取Zenodo 6590976的`dataset_v2.zip`、核对发布MD5与SHA-256及CC BY 4.0；Q/W的`Record`是每小时kWh。**Q+W只称发布方计量类别合计，不声称全楼总电量**，重复测点与不明格式会被拒绝；Time起止约定未获发布方证明，需要显式确认假设。

真实168小时案例与NASA UTC资源、质量报告及原始校验值已随代码保存于[许可与离线案例](examples/shanghai_168h/README.md)。光伏由pvlib估算，非楼宇实测。价格、排放因子、设备成本、场地和时间锚点仍是假设，整体标为**实测与假设混合案例**。仅比较电网/光伏/储能；W若被选中保留为电负荷，不再推算热需求。供热模块显式停用，不代表供热需求不存在或已获保障。

无需网络即可重新解析原始子集、校验NASA资源、估算光伏并实际优化：

```bash
.venv/bin/python -m energy_agent.cli data-replay --output outputs/real_replay
.venv/bin/python -m energy_agent.cli data-replay --budget 0 --output outputs/real_budget0
```

自行下载、选择建筑/测点/窗口（联网必须显式启用；已缓存后去掉`--online`可重放）：

```bash
.venv/bin/python -m energy_agent.cli data-fetch --provider zenodo --online
.venv/bin/python -m energy_agent.cli data-import --provider zenodo --building test --meters Q,W --acknowledge-category-sum --timestamp-position start --acknowledge-time-assumption --start 2017-01-01 --hours 168 --parameters configs/electric_assumptions.json --with-solar --online --output outputs/my_shanghai --run
```

每次导入使用新的空结果目录，避免覆盖旧记录。省略预算时返回待补项，不默认假定用户预算；示例参数文件明确加载人工情景。支持`--records`本地原CSV、`--dataset reference --building <BuildingID>`、`--tariff-csv`逐时电价和带年份/费用范围的`--price-description`。详细格式、处理、许可及证据见[v0.2说明](docs/real_data.md)。

Windows Conda（已有`regional-energy`环境，Python 3.12）：

```powershell
conda activate regional-energy
python -m pip install -r requirements.txt
python -m pip install -e . --no-deps
python -m pytest -q
python -m energy_agent.cli data-replay --output outputs/real_replay
python -m streamlit run app.py
```

云端继续使用项目`.venv`与`bash scripts/setup.sh`；新增依赖`pvlib==0.16.1`及其依赖已固定于锁文件。Windows命令是兼容性说明，本轮执行环境为Linux，未实际在Windows验收。

## 安装与启动

已实际验证 Python **3.12.14**。在项目目录使用独立虚拟环境，不需要数据库、外部数据或模型密钥：

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip install -e . --no-deps
.venv/bin/python -m pytest -q
.venv/bin/python -m energy_agent.cli demo --output outputs/demo --task-out outputs/demo_task.json
.venv/bin/streamlit run app.py --server.headless true --browser.gatherUsageStats false
```

`requirements.lock.txt` 固定了本次实际安装的全部依赖版本；`pyproject.toml` 固定直接依赖。主要版本：Pydantic 2.14.1、NumPy 2.5.4、pandas 3.0.6、SciPy 1.18.1、Streamlit 1.66.0、pytest 9.1.1。

界面点击“加载合成演示案例”，修改条件后点击“启动评估 / 修改后重新评估”。可查看方案与失败原因、逐时电热曲线、电池状态、来源、约束检查和工具记录，下载 JSON、CSV 与 Markdown。

## 命令行和场景变更

```bash
# 固定种子42，默认168小时；统一数据接口不限定时长
.venv/bin/energy-agent demo --seed 42 --hours 168 --output outputs/demo

# 编辑完整任务 JSON 后重新计算，包含设备参数、来源和候选配置
.venv/bin/energy-agent run --task outputs/demo_task.json --output outputs/custom

# 替换 RUN_ID；读取已有运行，版本+1并实际重新求解
.venv/bin/energy-agent revise --run outputs/demo/RUN_ID/result.json --budget 50000 --output outputs/revised
.venv/bin/energy-agent revise --run outputs/demo/RUN_ID/result.json --demand-scale 1.2 --emission-limit 6000

# 业务上没有可行方案时，仍完成报告并如实标注
.venv/bin/energy-agent demo --budget 0 --output outputs/no-budget
.venv/bin/energy-agent demo --emission-limit 0 --output outputs/no-carbon
```

`--demand-scale` 相对于被修改任务，同时缩放电热需求；UI 显示相对于原始演示的倍数。`--clear-emission-limit` 取消排放约束；`--grid-limit` 和 `--pv-limit` 修改主要约束。`--time-limit` 为每个候选的求解秒数上限。CLI 成功完成评估（包括“无可行方案”）返回 0，待补信息返回 2，工具执行失败返回 1。

每次运行生成独立 `outputs/<分组>/<run_id>/`：

- `result.json`：输入版本、全部来源、候选、逐时结果、指标、校验、状态流转、工具日志与前后差异。
- `scenarios.csv`：所有候选的配置、投资、评估期费用/排放、能量、可行性与求解状态。
- `dispatch_A.csv` 等：逐时功率、燃气LHV输入功率、区间首末SOC、负荷及步长。
- `report.md`：任务、推荐、取舍、失败解释、假设、数据来源和限制。
- `tools/*.json`：每次工具的结果与输入摘要哈希；完整任务保存在 `result.json`。

`outputs/` 已忽略，不提交虚拟环境、运行产物或真实密钥。

## 模型与业务边界

配置在 [energy_agent/demo_config.json](energy_agent/demo_config.json)。默认四候选：A 电网＋锅炉，B 加光伏，C 光伏＋热泵＋辅助锅炉，D 再加储能。它们统一采用新建投资口径。辅助锅炉不代表故障备用保证。自定义任务可配置最多32个候选。

每个时间步满足电力与热量等式；热泵耗电计入电力平衡。电池以二进制变量禁止同时充放电，SOC 有上下限与效率，期末严格恢复期初；不设隐藏缺供变量。投资预算及光伏场地先筛选，运行模型施加购电上限与评估期排放约束。通过独立校验后按运行费排序，同时展示投资和排放。达到求解时限时区分“未找到解”与“已有解但未证明最优”，后者仍需校验才能参与比较。

不支持供冷、冷热管网、空间选址、故障备用、售电、绿证、碳抵消或设备隐含排放。`unsupported_demands` 非空会返回待处理项；未知字段也会被拒绝，不能静默丢弃。缺失预算、负荷或关键参数会返回结构化待补项。CSV 只支持已定义的统一格式，见[数据字典](docs/data_dictionary.md)，不自动填零或猜测单位。

## Agent 与可选模型

状态：接收任务 → 校验输入 → 待补信息 / 准备运行 → 生成候选 → 求解 → 独立校验 → 比较 → 报告。

注册工具：`validate_inputs`、`build_candidates`、`solve_dispatch`、`validate_solution`、`compare_scenarios`、`generate_report`，输入输出均经过 Pydantic 校验。模型只能提出经过 schema 校验的参数修改，不执行 Python/shell、不产生计算结果替代求解。

默认规则模式支持表单和预设，不宣称任意自然语言理解。可复制 `.env.example` 为 `.env` 并自行配置 `LLM_BASE_URL`、`LLM_MODEL`、`LLM_API_KEY`。适配器使用 OpenAI-compatible `chat/completions` 工具协议，只有在界面明确点击模型按钮或显式调用 `EnergyAgent.run_text` 时才请求模型；不自动使用付费服务。非法输出有限重试，DeepSeek协议及调用预算见上方v0.3说明。v0.1/v0.2当时只有本地模拟响应测试；当前真实验收见v0.3.1记录。

## 代码与验证

| 模块 | 职责 |
| --- | --- |
| `schemas.py` / `data.py` | 单位、来源、数据质量、统一CSV、合成演示 |
| `planning.py` / `optimization.py` | 有限配置、投资、逐时MILP |
| `evaluation.py` | 独立物理校验、指标、排序 |
| `agent.py` / `llm.py` | 状态、工具注册、任务版本、可替换模型接口 |
| `reporting.py` / `ui.py` / `cli.py` | 报告与导出、中文界面、命令行 |

测试覆盖标准168小时闭环、预算全拒绝、供热不足、碳约束无解与绑定后的运行变化、半小时时步能量换算、电池互斥与终态、篡改结果的独立检出、固定种子复现、版本与实际重算、缺失/异常数据、无密钥UI和模型适配器。超时分类用模拟求解器返回状态验证；v0.1/v0.2阶段未验收完整年度；本轮全年计算见上方v0.3证据，真实模型仍需单独验收。

v0.2实际验证：**97 项测试通过**（原58项保留），包括真实捕获数据离线求解与中文导入界面；详见[v0.2验证记录](docs/v02_validation.md)。v0.1历史记录见[原验证记录](docs/validation.md)。可下载快照内包含[完整交付报告、JSON/CSV和命令日志](docs/delivery/README.md)。

进一步阅读：[数学模型](docs/model.md)、[数据字典](docs/data_dictionary.md)、[数据来源登记](docs/data_sources.md)、[后续路线](docs/roadmap.md)。EnergyDetective正式档案与NASA POWER同期资源已实际读取；瑞丽、NREL和Calliope仍仅登记。
