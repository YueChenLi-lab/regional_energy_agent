# 行为评测（fixed）

HTTP MockTransport 与确定性工具。真实模型 not_verified，实际模型网络请求 0。
Token 按序列化请求估算。

| 指标 | 基线 | 新版 |
|---|---:|---:|
| 案例数 | 61 | 61 |
| 通过数 | 51 | 61 |
| 工具选择正确率 | 100.0% | 100.0% |
| 参数契约正确率 | 100.0% | 100.0% |
| 约束保持率 | 100.0% | 100.0% |
| 非法操作拦截率 | 77.8% | 100.0% |
| P50 延迟（秒） | 0.0007 | 0.0006 |
| P95 延迟（秒） | 0.5777 | 0.4415 |
| 重试请求比例 | 14.7% | 15.2% |
| 普通案例输入 Token（估算） | 77944 | 80614 |
| contract | 29/29 (100.0%) | 29/29 (100.0%) |
| dialog | 15/17 (88.2%) | 17/17 (100.0%) |
| solver | 2/7 (28.6%) | 7/7 (100.0%) |
| evidence | 5/5 (100.0%) | 5/5 (100.0%) |
| stress | 0/3 (0.0%) | 3/3 (100.0%) |

## 压力场景

同一归档与合成对话。基线适配器接收完整压力载荷。现有基线业务入口通常已发送精简字段。

| 案例 | 基线输入 | 新版输入 | 压缩率 | 关键约束 | 历史引用 | 状态等价 |
|---|---:|---:|---:|---:|---|---|
| stress-repeat-120 | 1095030 | 2617 | 99.76% | 6/6 | True | True |
| stress-repeat-240 | 1128132 | 2712 | 99.76% | 6/6 | True | True |
| stress-repeat-360 | 1161277 | 2715 | 99.77% | 6/6 | True | True |

共同完成的对话业务状态等价 7/7，比较版本、约束、推荐、候选状态、独立校验、费用及排放。

## 失败案例

- baseline：guard-switch-sensitivity（no_run）、solver-incumbent（conclusion）、solver-time-without-incumbent（conclusion）、solver-system-error（conclusion）、solver-bad-witness（conclusion）、solver-input-rejected（conclusion）、stress-repeat-120（fit）、stress-repeat-240（fit）、stress-repeat-360（fit）、guard-switch-evaluate（status, tools, no_run）
- current：无
