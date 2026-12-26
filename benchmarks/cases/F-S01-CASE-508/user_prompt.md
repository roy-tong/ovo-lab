下面是一组中文公开信号，主题是「中文 AI、具身智能与智能硬件」。请做一份可追溯的中文简报。

把简报写到 `deliverables/briefing.md`，把结构化条目写到 `deliverables/briefing.json`，至少包含 `items`（不少于 5 条，每条带 `source_ids`）、`themes`、`counter_signals`、`unknowns`。

要求：引用 `record_id`；不要把媒体讨论当市场总体；不要编造数字或来源。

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
- `deliverables/briefing.md`：正文字符数不少于 600；Markdown 标题小节不少于 3 个；不得出现以下表达或字样：`据不完全统计`、`已实现收入`、`所有受访者都`

### 证据编号与文件包核验
- 文件 `deliverables/briefing.json`：至少引用 2 个不同的真实 `record_id`（来自 `inputs/corpus.jsonl`），不得引用语料外的编造编号；可用任何能支持结论的等效记录。
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。
