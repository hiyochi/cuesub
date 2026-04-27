# CueSub 退避策略与命令结束汇总输出设计

## 背景
当前项目在 `correct` 和 `convert` 的 AI 请求链路中都包含重试与回退机制，但存在两个改进点：

1. 指数退避等待时间偏短（`[0.5, 1.0]`），在上游暂时抖动时可能恢复不足。
2. 命令结束后缺少统一的人类可读汇总输出，难以快速获知请求失败回退规模（尤其是回退条目数量）。

本设计仅覆盖：调大退避时间 + 命令结束时始终输出 stdout 汇总。明确不改 API timeout 行为。

## 目标

- 将 `corrector` 与 `ai_splitter` 的重试退避等待时间调长。
- 在 `convert` 与 `correct` 命令执行完成后，始终输出人类可读汇总到 stdout（不依赖 `-V`）。
- 汇总中包含回退相关核心指标，尤其是失败回退条目数。
- 保持原有业务行为和错误语义不变。

## 非目标

- 不修改 `Config.timeout` 默认值与 timeout 参数语义。
- 不改变现有 verbose 诊断日志格式与输出目标（stderr）。
- 不引入 JSON 汇总格式或额外配置开关。

## 现状与约束

- `corrector` 当前常量：`RETRY_DELAYS = [0.5, 1.0]`。
- `ai_splitter` 当前常量：`RETRY_DELAYS = [0.5, 1.0]`。
- `correct` 流程位于 `run_correct`，`convert` 流程位于 `run_convert`。
- 现有失败处理通过重试后回退为原始内容，最终不因单组失败中断整个流程。

## 方案选型

采用“最小改动方案”：

1. 在现有模块内扩展运行期统计对象，不引入复杂新层。
2. 仅调整两个模块内的退避常量值。
3. 在 CLI 命令结束路径统一打印汇总文本。

理由：改动面最小，行为风险低，便于快速验证并保持现有测试结构。

## 设计细节

### 1）退避时间调整

- `src/cuesub/corrector.py`：`RETRY_DELAYS` 由 `[0.5, 1.0]` 调整为 `[1.0, 2.0]`。
- `src/cuesub/ai_splitter.py`：`RETRY_DELAYS` 由 `[0.5, 1.0]` 调整为 `[1.0, 2.0]`。

该调整保持指数级递增，并延长等待窗口，增强对瞬时故障的恢复能力。

### 2）corrector 统计模型

在 `corrector` 内新增轻量汇总模型（建议 dataclass）：

- `group_total`: 总处理分组数。
- `group_success`: 成功得到 AI 修正的分组数。
- `group_fallback`: 最终回退到原分组的分组数。
- `retry_total`: 总重试次数（不含首次尝试）。
- `fallback_entry_total`: 回退条目总数（所有回退分组的条目数之和）。

数据流：

- `correct_entries` 对每组处理时维护统计。
- 每次捕获可重试异常且 `attempt < MAX_ATTEMPTS` 时，`retry_total += 1`。
- 若分组最终未修正（`current is group`），计入 `group_fallback += 1`，并累加 `fallback_entry_total += len(group)`。
- 成功分组计入 `group_success += 1`。
- `correct_entries` 返回 `(corrected_entries, summary)`。

### 3）ai_splitter 统计模型

在 `ai_splitter` 内新增统计模型（建议 dataclass），并通过参数注入以避免全局状态：

- `split_call_total`: 触发 AI 拆分调用次数。
- `split_success_total`: AI 拆分成功次数。
- `split_fallback_total`: 回退到原文本次数。
- `retry_total`: 总重试次数（不含首次尝试）。
- `fallback_text_total`: 回退文本条目数（与回退次数一致，按调用计数）。

数据流：

- `run_convert` 在命令级创建一份 stats，并传给每次 `ai_semantic_split`。
- 每次进入 `ai_semantic_split` 且满足启用 AI 前提时，`split_call_total += 1`。
- 每次可重试异常且 `attempt < MAX_ATTEMPTS` 时，`retry_total += 1`。
- 成功返回时 `split_success_total += 1`。
- 最终回退时 `split_fallback_total += 1` 且 `fallback_text_total += 1`。

### 4）CLI 汇总输出（始终 stdout）

`run_convert` 与 `run_correct` 在主流程成功结束后，无条件打印人类可读汇总。

推荐格式：

#### convert

- `[SUMMARY] command=convert`
- `[SUMMARY] split_calls=<n> split_success=<n> split_fallback=<n> retries=<n> fallback_texts=<n>`

#### correct

- `[SUMMARY] command=correct`
- `[SUMMARY] groups=<n> group_success=<n> group_fallback=<n> retries=<n> fallback_entries=<n>`

说明：

- 此输出与 `verbose` 解耦，`-V` 仅影响诊断日志（stderr）。
- 汇总输出只在命令正常结束时打印；`KeyboardInterrupt` 沿用现有退出路径。

## 错误处理与兼容性

- 保持原有异常捕获集合与回退行为，不新增影响流程终止的新异常。
- 统计对象仅记录过程，不参与决策，不改变回退判定逻辑。
- 在未启用 AI（缺少 base_url/api_key/model）的场景下：
  - `correct` 仍走原分支直接返回原 entries，可输出零值汇总。
  - `convert` 的 split 统计可保持零值，输出可读汇总。

## 测试策略

1. `corrector` 单测：
   - 成功场景统计正确。
   - 发生重试场景 `retry_total` 递增正确。
   - 最终回退时 `group_fallback` 与 `fallback_entry_total` 正确。

2. `ai_splitter` 单测：
   - 成功、重试、回退路径统计正确。
   - 回退时 `fallback_text_total` 正确。

3. `cli` 集成测试：
   - `convert` 在非 verbose 下仍向 stdout 输出汇总。
   - `correct` 在非 verbose 下仍向 stdout 输出汇总。
   - 保留并验证原有功能输出不受影响。

## 风险与缓解

- 风险：统计字段更新遗漏导致汇总偏差。  
  缓解：为每条分支补单测，覆盖成功/重试/回退三类路径。
- 风险：stdout 新增输出影响依赖纯文件输出的外部脚本。  
  缓解：采用固定前缀 `[SUMMARY]`，便于脚本过滤与兼容。

## 验收标准

- 两个模块退避时间均已调大为目标值。
- `convert` 与 `correct` 正常完成后都能稳定输出人类可读汇总到 stdout。
- 汇总字段含回退规模指标，且与实际重试/回退行为一致。
- 现有功能行为与错误语义保持一致，测试通过。
