# JSON 到 SRT 功能设计

## 1. 背景与目标

实现一个 CLI 工具，从符合既定结构的 JSON 文件中生成 SRT 字幕文件。

核心目标：

- 仅使用 `segments` 数据。
- 每个最终句子（或子句）生成一个独立 SRT 条目。
- 先按停顿标点切分；仅对超长子句调用 AI 语义切分。
- 使用 `words` 进行时间对齐。
- 文本输出前移除左右空白。

## 2. 范围与非范围

### 2.1 范围

- 输入：本地 JSON 文件。
- 输出：本地 `.srt` 文件。
- 支持 `.env` 和 `CUESUB_` 前缀环境变量。
- 支持 OpenAI 兼容接口用于超长句语义切分。

### 2.2 非范围

- 不处理 `word_segments`。
- 不做多语言特定分词策略扩展（仅按当前规则处理）。
- 不实现 GUI。

## 3. 需求确认

### 3.1 输入结构

- 仅消费 `segments`。
- 每个 `segment` 包含：`start`、`end`、`text`、`words`。
- `words` 每项包含：`word`、`start`、`end`、`score`。

### 3.2 文本切分规则

1. 对 `segment.text` 先做 `strip()`。
2. 先按停顿标点切分：`,，、.。!?！？;；`。
3. 切分时保持成对标点完整性：`()（）""“”`。
4. 若某个切分结果长度超过上限（默认 `80`），仅对该子句调用 AI 语义切分。

### 3.3 AI 切分失败处理

- AI 调用失败时进行指数退避重试，共 3 次。
- 3 次仍失败，则保留该子句继续生成 SRT。
- 记录相关信息并输出到 `stdout`。

### 3.4 SRT 粒度与格式

- 每个最终句子/子句一个独立 SRT 条目。
- 时间格式：`HH:MM:SS,mmm`。
- 字幕文本在写入前做左右空白清理。

### 3.5 时间对齐

- 优先使用基于 `words` 的精准匹配。
- 若无法精准匹配，使用 `RapidFuzz` 进行模糊匹配，定位最可能词窗口。
- 允许相邻字幕条目的时间边界重叠。
- 单条内保证 `start <= end`。

## 4. 架构设计（方案 A：分层流水线）

### 4.1 流水线

1. Input Layer：读取并校验 JSON，提取 `segments`。
2. Text Split Layer：标点切分 + 超长子句 AI 切分。
3. Time Align Layer：按 `words` 将子句映射到时间区间。
4. SRT Render Layer：格式化时间、编号、渲染文本。
5. CLI Layer：参数、配置合并、执行编排。

### 4.2 模块划分

- `src/cuesub/cli.py`
- `src/cuesub/config.py`
- `src/cuesub/models.py`
- `src/cuesub/parser.py`
- `src/cuesub/splitter.py`
- `src/cuesub/ai_splitter.py`
- `src/cuesub/aligner.py`
- `src/cuesub/srt.py`
- `src/cuesub/logging_utils.py`（可选）

## 5. 配置与参数

### 5.1 CLI 形态

示例：

`cuesub convert input.json -o output.srt --max-len 80`

建议参数：

- `input`
- `-o, --output`
- `--max-len`
- `--base-url`
- `--api-key`
- `--model`
- `--timeout`

### 5.2 配置优先级

1. CLI 参数
2. `.env` / 环境变量（`CUESUB_*`）
3. 默认值

环境变量示例：

- `CUESUB_BASE_URL`
- `CUESUB_API_KEY`
- `CUESUB_MODEL`
- `CUESUB_TIMEOUT`

## 6. AI 接口契约

### 6.1 调用方式

- 使用 `httpx` 调用 OpenAI 兼容 Chat Completions 端点。
- 地址：`{base_url}/chat/completions`。
- 鉴权：`Authorization: Bearer <api_key>`。

### 6.2 Prompt 约束

- 仅允许按语义切分，不允许改写语义。
- 输出 JSON 字符串数组。
- 子句尽量均衡，尽量不超过 `max_len`。
- 保留原文本语言与标点风格。

### 6.3 重试与日志

- 失败类型：网络错误、超时、非 2xx、返回不可解析、空结果。
- 指数退避：共 3 次。
- 最终失败回退原子句并记录日志到 `stdout`。

## 7. 对齐算法策略

### 7.1 精准匹配路径

- 在当前 `segment.words` 范围内顺序扫描。
- 为每个子句定位首尾词索引。
- 时间取 `first_word.start` 与 `last_word.end`。

### 7.2 模糊匹配路径

- 当精准匹配失败时，对候选词窗口做字符串拼接并使用 `RapidFuzz` 评分。
- 选择最高分且超过阈值的窗口作为匹配结果。
- 阈值以下时回退为 segment 的 `start/end`。

## 8. 错误处理

- 输入 JSON 结构无效时：明确报错并退出。
- 缺少 `segments` 或 `segments` 为空：报错并退出。
- 单个 segment 异常时：记录错误并继续处理后续 segment。
- AI 不可用不阻断主流程（按已确认回退策略继续输出）。

## 9. 测试策略与验收

### 9.1 单元测试

- 标点切分与成对符号完整性。
- 时间格式化边界。
- 配置优先级。
- 文本 `strip` 与空串过滤。

### 9.2 对齐测试

- 精准匹配成功场景。
- 模糊匹配成功场景（RapidFuzz）。
- 允许重叠边界场景。

### 9.3 AI 切分测试

- 成功返回场景。
- 失败重试 3 次后回退场景。
- `stdout` 日志输出验证。

### 9.4 集成测试

- 使用 `sample.json` 生成 SRT。
- 校验条目编号、时间格式、文本清理、仅基于 `segments` 输出。

### 9.5 验收标准

- 在默认配置下可稳定生成 `.srt`。
- 超长子句可走 AI 切分；AI 失败仍可产出可用结果。
- 关键路径具备测试覆盖，目标覆盖率 `80%+`。
