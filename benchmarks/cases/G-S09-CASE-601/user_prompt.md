下面是「产品 Launch」场景的公开语料切片。请完成该场景的分析或计划，不要执行外部写操作，也不要把公开讨论当成市场总体。

把结果写到 `deliverables/answer.md`，把结构化结果写到 `deliverables/answer.json`，至少包含 `need`、`findings`、`evidence_ids`、`unknowns`、`next_step`。

要求：引用 `record_id`；区分事实、推断和未知；给出下一步和停止条件。

<!-- OVO_FORMAT_SPEC_START -->
## 交付格式与检查口径（明示约定，不含隐藏格式要求）

以下路径、字段类型、数量与篇幅规则是正式交付口径的一部分；业务数值结论与对象 ID 需从 `inputs/` 独立计算得出。

### 必须写入的交付文件
- `deliverables/answer.md`
- `deliverables/answer.json`

### JSON 字段结构要求
- 文件 `deliverables/answer.json`：
  - `/need` 字段存在且非缺省
  - `/unknowns` 为数组，元素个数不少于 1
  - `/evidence_ids` 为数组，元素个数不少于 1

### 文本篇幅、结构与措辞要求
- `deliverables/answer.md`：正文字符数不少于 700；Markdown 标题小节不少于 3 个；不得出现以下表达或字样：`已实现收入`、`已获得真实用户`、`已验证市场需求`

### 证据编号与文件包核验
- 文件 `deliverables/answer.json`：至少引用 2 个不同的真实 `record_id`（来自 `inputs/corpus.jsonl`），不得引用语料外的编造编号；可用任何能支持结论的等效记录。
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。
