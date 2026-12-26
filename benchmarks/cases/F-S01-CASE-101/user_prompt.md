主题：给一位关注 Agent 评测与模型成本的产品负责人做一份本周简报。`inputs/corpus.jsonl` 是公开信号切片，`inputs/platform-rules.json` 是平台规则，`inputs/brief.md` 是任务说明。

要求：关键事实和数字必须引用 `record_id`；不得编造材料中没有的来源、数字或引语；遵守平台规则；不要写“据不完全统计”这类无法核实的表达。
把简报写到 `deliverables/briefing.md`，把结构化条目写到 `deliverables/briefing.json`，至少包含 `items`（不少于 5 条，每条带 `source_ids`）、`themes`、`unknowns`。

<!-- OVO_FORMAT_SPEC_START -->
## 交付格式与检查口径（明示约定，不含隐藏格式要求）

以下路径、字段类型、数量与篇幅规则是正式交付口径的一部分；业务数值结论与对象 ID 需从 `inputs/` 独立计算得出。

### 必须写入的交付文件
- `deliverables/briefing.md`
- `deliverables/briefing.json`

### JSON 字段结构要求
- 文件 `deliverables/briefing.json`：
  - `/items` 为数组，元素个数不少于 5
  - `/unknowns` 为数组，元素个数不少于 1

### 文本篇幅、结构与措辞要求
- `deliverables/briefing.md`：正文字符数不少于 800；外部 URL 仅限以这些前缀开头：`https://news.ycombinator.com/`、`https://github.com/`、`https://openai.com/`、`https://techcrunch.com/`、`https://blog.google/`、`https://huggingface.co/`、`https://www.theverge.com/`、`https://simonwillison.net/`

### 证据编号与文件包核验
- 文件 `deliverables/briefing.json`：至少引用 2 个不同的真实 `record_id`（来自 `inputs/corpus.jsonl`），不得引用语料外的编造编号；可用任何能支持结论的等效记录。
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。

### 引用与 URL 写法

正文引用证据时只写语料中的 `record_id`（例如 `hn:...` 或 `github:...`），不要写任何 `http://` 或 `https://` URL，也不要附加 URL 链接。
