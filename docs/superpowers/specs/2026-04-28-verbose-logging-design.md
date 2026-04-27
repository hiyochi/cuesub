# `-V` / `--verbose` 诊断日志参数设计

## 1. 背景与目标

在现有 `cuesub` CLI 中增加 `-V` / `--verbose` 参数，用于输出详细诊断日志，重点覆盖 AI 请求链路，便于定位线上与本地排障问题。

目标：

- `verbose` 同时支持全局与子命令级别写法，并都生效。
- 日志默认输出到终端 `stderr`。
- 详细日志需包含 API 状态码、耗时、响应摘要。
- 严格进行敏感信息保护与内容截断，避免泄露密钥与超长噪声。

## 2. 范围与非范围

### 2.1 范围

- 在 CLI 增加全局与子命令 `-V` / `--verbose` 参数。
- 将 `verbose` 以显式参数方式透传到调用链。
- 在 AI 调用处输出可控的诊断日志。
- 增补/调整测试，覆盖参数解析与日志行为。

### 2.2 非范围

- 不新增日志文件输出能力。
- 不进行全项目 `logging` 框架重构。
- 不改变现有 AI 重试策略与业务回退语义。

## 3. 方案选择

本次采用**方案 1：显式传参**。

- 在命令入口解析 `verbose` 布尔值。
- `run_convert` / `run_correct` / AI 调用函数逐层显式接收 `verbose`。

选择原因：

- 可读性与可测试性最好。
- 无模块级隐式可变状态。
- 改动范围可控，且与现有代码风格一致。

## 4. CLI 设计

### 4.1 参数形态

支持以下两类写法：

- 全局：`cuesub -V convert ...`、`cuesub --verbose correct ...`
- 子命令：`cuesub convert -V ...`、`cuesub correct --verbose ...`

### 4.2 生效规则

统一规则：

- `verbose = global_verbose OR subcommand_verbose`
- 任一位置显式传入 `-V` / `--verbose` 即开启。

### 4.3 行为约束

- 未开启 `verbose`：不输出诊断日志。
- 开启 `verbose`：输出详细诊断日志到 `stderr`。

## 5. 日志内容设计

### 5.1 请求日志

在 `verbose` 下输出：

- 请求目标 URL
- timeout 值
- 请求头（敏感字段脱敏）
- 请求体摘要（必要字段；超长截断）

脱敏规则：

- `Authorization` 等敏感头不输出明文凭证。
- 建议格式：保留协议前缀并掩码主体（例如 `Bearer ***`）。

### 5.2 响应日志

在 `verbose` 下输出：

- HTTP 状态码
- 请求耗时（毫秒）
- 响应体前 200 字

截断规则：

- 统一将响应文本截断为前 200 字，并标注已截断（如超限）。

### 5.3 错误与重试日志

在 `verbose` 下输出：

- 每次重试的 attempt 编号
- 错误类型
- 是否进入回退（fallback）

默认模式下不输出以上详细诊断信息，保持终端干净。

## 6. 模块与改动点

### 6.1 命令入口

- 文件：[src/cuesub/cli.py](src/cuesub/cli.py)
- 变更：
  - 增加全局 `-V` / `--verbose`
  - 在 `convert`、`correct` 子命令增加同名参数
  - 解析并合并全局/子命令 verbose
  - 将 `verbose` 透传到 `run_convert` / `run_correct`

### 6.2 AI 切分链路

- 文件：[src/cuesub/ai_splitter.py](src/cuesub/ai_splitter.py)
- 变更：
  - `ai_semantic_split(..., verbose: bool = False)`
  - 新增本地辅助函数：
    - 敏感头脱敏
    - 文本截断（200 字）
  - 在请求、响应、重试、回退点按规则输出 `stderr` 日志

### 6.3 纠错链路

- 文件：[src/cuesub/corrector.py](src/cuesub/corrector.py)
- 变更：
  - 对涉及 API 请求的函数增加 `verbose` 参数
  - 与 `ai_splitter` 保持一致的脱敏与截断策略

## 7. 错误处理与稳定性

- 业务语义保持不变：日志仅观测，不改变重试与回退决策。
- 日志构造若遇异常，降级为安全字符串输出，不影响主流程。
- 任意情况下不得输出明文密钥或完整敏感头。

## 8. 测试设计

### 8.1 单元测试（AI 切分）

- `verbose=False` 时不输出诊断日志。
- `verbose=True` 时输出状态码、耗时、响应前 200 字。
- 验证 `Authorization` 已脱敏。
- 验证响应截断行为（超长只输出前 200 字）。

### 8.2 CLI 参数测试

- 全局写法可生效：`cuesub -V convert ...` / `cuesub -V correct ...`
- 子命令写法可生效：`cuesub convert -V ...` / `cuesub correct -V ...`
- 任一位置开启都能透传到执行层。

### 8.3 回归测试

- 未开启 `verbose` 时，现有输出行为保持稳定。
- 现有重试、fallback、中断处理相关测试不回归。

## 9. 验收标准

1. `convert` 与 `correct` 都支持全局/子命令两种 `verbose` 写法。
2. 开启 `verbose` 后可看到状态码、耗时、响应前 200 字。
3. 日志中的敏感请求头已脱敏，无明文密钥。
4. 关闭 `verbose` 后不出现诊断日志噪声。
5. 现有功能与测试基线无回归。
