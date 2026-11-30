# 工程验收记录 · 2026-11-30

基线为 84540d45aebb98fad9a81553853e30292ece6d48。当前任务目录起初没有 Git 工作树。根据指定 GitHub 地址克隆到任务工作区，在干净基线上创建 feat/reliable-agent-engineering，另用脱离分支的工作树执行基线。没有推送。既有测试及历史归档保留。

## 环境和命令

Windows 11 build 26300，20 个逻辑处理器，Python 3.12.14 x64，SciPy 1.18.1、NumPy 2.5.4、pandas 3.0.6、Pydantic 2.14.1、Streamlit 1.66.0、pytest 9.1.1。使用项目锁文件安装依赖，pip check 与 compileall 通过。测试使用离线合成案例、许可数据或模拟传输。实际付费及真实模型请求均为 0。

| 检查 | 命令与范围 |
|---|---|
| 基线、升级回归 | python -m pytest -q --basetemp SHORT_DIR --junitxml=TEST_RESULT.xml，在独立工作树运行 |
| 最小闭环 | python -m energy_agent.cli demo --seed 42 --hours 6 --time-limit 10 --output NEW_DIR --task-out TASK.json |
| 固定集比较 | python -m energy_agent.cli eval --baseline BASELINE_WORKTREE --output NEW_DIR |
| 开发集比较 | python -m energy_agent.cli eval --split dev --baseline BASELINE_WORKTREE --output NEW_DIR |
| 调用链 | python -m energy_agent.cli trace --file TRACE.jsonl |
| 并发实验 | python -m energy_agent.cli regret-bench --repeats 2 --output NEW_DIR |

测试使用各自新的短路径临时目录。默认 Windows 沙箱临时路径过长时，原基线首轮为 257 通过、116 失败。缩短临时目录后，原基线为 **365 通过、8 失败（296.20 秒）**。剩余项集中在对话回执和嵌套决策归档。多个决策演示栈记录了 WinError 3/206。新版对长路径使用 Win32 扩展形式，沿用既有文件名和版本绑定。 [基线回归概要](reliable_agent_evidence/pytest_baseline.txt)

新版完整回归 **387 通过，0 失败，0 跳过（364.02 秒）**，包含原 373 项和新增 14 项。其中一个原 Streamlit AppTest 在当前 Windows 主机上触发了默认 3 秒运行上限，测试等待时间改为 30 秒，原业务断言保留。 [最终回归日志](reliable_agent_evidence/pytest_current.txt)

## 结果

基线与新版 6 小时演示均完成。A/B/C/D 四个候选均 optimal 并通过独立复核，推荐 C。C 的评估期购能费为 180.72 元，运行排放为 261.57 kgCO2e。基线运行 ac735b5f36704b11bc5067bd32ce4995，新版运行 e6bc1219a20345cb933a2c0e65788b10。新版 Trace 有 12 个工具、4 个求解器、4 个验证、2 个报告、1 个请求 Span。该演示不经模型，模型 Trace 由模拟故障用例验收。 [离线调用链](reliable_agent_evidence/demo_trace.jsonl)

| 固定集指标 | 基线 | 新版 |
|---|---:|---:|
| 案例全断言通过 | 51/61 | 61/61 |
| 开发集全断言通过 | 6/6 | 6/6 |
| 越权拦截 | 7/9 | 9/9 |
| 工具选择与参数契约 | 8/8 | 8/8 |
| 修改后约束保持 | 4/4 | 4/4 |
| 求解器状态区分 | 2/7 | 7/7 |
| 共同完成对话的业务状态等价 | — | 7/7 |
| P50 / P95 案例耗时 | 0.0007 / 0.5777 秒 | 0.0006 / 0.4415 秒 |
| 重试请求占比 | 14.7% | 15.2% |
| 普通案例输入 Token 估算合计 | 77,944 | 80,614 |

新增的上下文压力测试把同一份 8760 小时许可归档和合成历史交给适配器。以 240 轮为例，估算线协议输入从 1,128,132 降至 2,712，压缩率 99.76%。三组场景均保留全部 18 项受保护字段，解析 3/3 历史引用，业务状态快照一致。该比较测量全量压力载荷对有界载荷。原基线业务入口通常已经发送精简字段，普通固定集的合计 Token 实际上升。共同完成的 7 个真实计算或只读对话另比对版本、约束、推荐、候选状态、独立验证、费用及排放。 [固定集报告](reliable_agent_evidence/eval_fixed.md) · [开发集报告](reliable_agent_evidence/eval_dev.md) · [基线逐条证据](reliable_agent_evidence/eval_baseline.json) · [新版逐条证据](reliable_agent_evidence/eval_current.json)

基线失败包括两项越权重算入口、五项求解状态误报、三项上下文窗口超限。新版非法 schema、模型超时/HTTP 503 不可用、求解超时及独立校验失败由故障注入覆盖。模型请求和错误正文未进入 Trace。有效计算结果的解释服务超时时复用已归档计算与确定性报告。只读观测通过 Streamlit AppTest 检查。真实供应商 Token、费用和开放语言质量均未核实。

## 进程池实验

24 小时合成，3 配置×4 情景，种子 42。每次执行使用同一份经确认的基准和输入指纹，单元时限 5 秒、批次预算 60 秒。每种策略实际执行两次，12/12 单元返回并经独立复核，费用、排放、状态和推荐均一致（绝对误差 0.0001）。墙钟含排程、池启动和归档。峰值内存取各进程生命周期的工作集峰值。

| 策略 | 两轮墙钟 | 吞吐范围 | 任务 P95 范围 | 父进程峰值 | 最大工作进程峰值 |
|---|---:|---:|---:|---:|---:|
| 串行，HiGHS 默认线程 | 1.385–1.933 秒 | 6.21–8.66 单元/秒 | 0.1442–0.2605 秒 | 125.5–126.0 MiB | — |
| 2 进程×1 HiGHS 线程 | 8.478–11.092 秒 | 1.08–1.42 单元/秒 | 0.1758–2.8033 秒 | 124.2–124.6 MiB | 124.3–124.4 MiB |
| 2 进程×2 HiGHS 线程 | 9.269–10.386 秒 | 1.16–1.29 单元/秒 | 0.1296–0.1446 秒 | 124.5–124.6 MiB | 124.6–124.8 MiB |

小案例未观察到加速，保留串行默认。测量运行在共享 Windows 主机，耗时包含现场负载。该轮未显式运行全年并发矩阵。已有全年归档用于只读压力验证，原测试中的全年业务计算按原验收命令执行。 [每轮测量](reliable_agent_evidence/regret_benchmark.md) · [逐单元比对](reliable_agent_evidence/regret_benchmark.json)

## 简历项目描述

- 为区域综合能源规划 Agent 实现基准版本绑定、受限结构化操作和有界工具上下文，用真实 8760 小时归档验证 3/3 历史引用和 18/18 关键字段保留。
- 建立 61 条固定行为评测及分离开发集，通过 MockTransport、确定性断言和原计算复核将可重放的固定集结果由 51/61 提至 61/61。
- 实现关联模型请求、求解和独立校验的 JSONL Trace。用两轮 12 单元实测比较串行、有界进程池和 HiGHS 线程配置，在结果一致的条件下保留串行默认。
