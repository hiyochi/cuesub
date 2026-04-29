# CueSub

将带时间戳的 JSON（仅使用 `segments`）转换为 `.srt` 字幕文件，并支持对已有 SRT 做误听修正。

## 功能特性

- 仅消费输入中的 `segments` 字段。
- 先按停顿标点切分句子：`,，、.。!?！？;；`。
- 保持成对标点完整性（如 `()（）""“”`）。
- 子句超过长度上限时，才调用 OpenAI 兼容接口做语义切分。
- AI 切分失败时指数退避重试（退避为 `1.0s`、`2.0s`，共 3 次尝试），最终回退原子句。
- 使用 `words` 做时间对齐；无法精准匹配时使用 `RapidFuzz` 模糊匹配。
- 允许相邻字幕时间重叠。
- 输出文本会自动 `trim`（去除左右空白）。
- 使用 `atomicwrites` 原子写入，避免中断导致目标文件损坏。
- 支持 `Ctrl + C` 快速中断，并清理临时文件。
- 新增 `correct` 子命令：按静默间隙分组调用 AI 修正字幕文本，保持条目数与时间轴不变。

## 环境要求

- Python >= `3.14`
- `uv`

## 安装与运行

在项目根目录执行：

```bash
uv sync --all-groups
```

转换命令：

```bash
uv run cuesub convert <input.json> [-o <output.srt>] [--max-len 80] [--base-url ...] [--api-key ...] [--model ...] [--timeout ...]
```

纠错命令：

```bash
uv run cuesub correct <input.srt> --hotwords "word1, word2" [-o <output.srt>] [--gap 1.5] [--overwrite] [--base-url ...] [--api-key ...] [--model ...] [--timeout ...]
```

示例：

```bash
uv run cuesub convert sample.json
uv run cuesub convert sample.json -o out.srt --max-len 60
uv run cuesub correct sample.srt --hotwords "Claude, CueSub"
uv run cuesub correct sample.srt --hotwords "Claude, CueSub" --gap 2.0 -o corrected.srt --overwrite
```

## 参数说明

### convert

- `input`：输入 JSON 路径。
- `-o, --output`：输出 SRT 路径（可选）。
  - 不传时默认输出到输入文件同目录、同文件名、扩展名改为 `.srt`。
- `--max-len`：单句长度上限，默认 `80`。
- `--base-url`：AI 接口基础地址。
- `--api-key`：AI 接口密钥。
- `--model`：模型名。
- `--timeout`：AI 请求超时时间（秒）。

### correct

- `input`：输入 SRT 路径。
- `--hotwords`：必填，逗号分隔热词字符串。
- `-o, --output`：输出 SRT 路径（可选）。
  - 不传时默认输出为 `<input_stem>.corrected.srt`。
- `--gap`：分组间隙阈值（秒），默认 `1.5`。
  - 仅当相邻条目间隙 `> gap` 时断组；`gap == 1.5` 不断组。
- `--overwrite`：允许覆盖已存在输出文件。
- `--base-url`：AI 接口基础地址。
- `--api-key`：AI 接口密钥。
- `--model`：模型名。
- `--timeout`：AI 请求超时时间（秒）。

纠错行为约束：

- 仅修正字幕文本，不改变条目数量、顺序与 `index/start/end` 时间轴。
- 单组 AI 失败（网络、超时、响应不合法等）时，该组原文透传并继续后续分组。

## 配置优先级

支持 `CLI` 参数、`.env` 文件、`CUESUB_*` 环境变量，优先级为：

`CLI > env > default`

可用环境变量：

- `CUESUB_MAX_LEN`
- `CUESUB_TIMEOUT`
- `CUESUB_BASE_URL`
- `CUESUB_API_KEY`
- `CUESUB_MODEL`

示例 `.env`：

```env
CUESUB_MAX_LEN=80
CUESUB_TIMEOUT=60
CUESUB_BASE_URL=https://api.example.com/v1
CUESUB_API_KEY=your_api_key
CUESUB_MODEL=gpt-4o-mini
```

## 命令结束汇总输出

`convert` 与 `correct` 在命令结束时都会向 `stdout` 输出人类可读汇总（与 `verbose` 无关）。

### correct 汇总字段

- `[SUMMARY] command=correct`
- `groups`：分组总数。
- `group_success`：AI 修正成功的分组数。
- `group_fallback`：回退原文的分组数。
- `retries`：总重试次数。
- `fallback_entries`：回退分组包含的条目总数。

### convert 汇总字段

- `[SUMMARY] command=convert`
- `split_calls`：触发 AI 语义切分的调用次数。
- `split_success`：AI 切分成功次数。
- `split_fallback`：回退原文次数。
- `retries`：总重试次数。
- `fallback_texts`：回退原文文本数量。


仅使用 `segments`，每个元素至少应包含：

- `start`（number）
- `end`（number）
- `text`（string）
- `words`（array）
  - `word`（string）
  - `start`（number）
  - `end`（number）

参考文件：

- [json_structure.json](json_structure.json)
- [sample.json](sample.json)

## 测试

```bash
uv run pytest -q
```

## License

MIT
