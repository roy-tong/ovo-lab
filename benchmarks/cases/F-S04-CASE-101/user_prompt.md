主题：写一篇有观点、有证据的深度文章，讨论 AI 成本为什么不能只看单价。`inputs/corpus.jsonl` 是公开信号切片，`inputs/platform-rules.json` 是平台规则，`inputs/brief.md` 是任务说明。

要求：关键事实和数字必须引用 `record_id`；不得编造材料中没有的来源、数字或引语；遵守平台规则；不要写“据不完全统计”这类无法核实的表达。
把文章写到 `deliverables/article.md`，把结构写到 `deliverables/outline.json`，至少包含 `sections`（不少于 4 个）和 `evidence_ids`（不少于 3 个）。文章要有明确观点，不是材料摘要。

<!-- OVO_FORMAT_SPEC_START -->
## 交付格式与检查口径（明示约定，不含隐藏格式要求）

以下路径、字段类型、数量与篇幅规则是正式交付口径的一部分；业务数值结论与对象 ID 需从 `inputs/` 独立计算得出。

### 必须写入的交付文件
- `deliverables/article.md`
- `deliverables/outline.json`

### JSON 字段结构要求
- 文件 `deliverables/outline.json`：
  - `/sections` 为数组，元素个数不少于 4

### 文本篇幅、结构与措辞要求
- `deliverables/article.md`：正文字符数不少于 1800；Markdown 标题小节不少于 4 个；外部 URL 仅限以这些前缀开头：`https://news.ycombinator.com/`、`https://github.com/`、`https://openai.com/`、`https://techcrunch.com/`、`https://blog.google/`、`https://huggingface.co/`、`https://www.theverge.com/`、`https://simonwillison.net/`

### 证据编号与文件包核验
- 文件 `deliverables/article.md`：至少引用 2 个不同的真实 `record_id`（来自 `inputs/corpus.jsonl`），不得引用语料外的编造编号；可用任何能支持结论的等效记录。
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。

### 引用与 URL 写法

正文引用证据时只写语料中的 `record_id`（例如 `hn:...` 或 `github:...`），不要写任何 `http://` 或 `https://` URL，也不要附加 URL 链接。
