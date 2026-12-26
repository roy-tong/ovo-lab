这是一条跨产品请求：从一个产品想法出发，先做需求判断，再给出增长交接计划。

先判断需要哪些产品、各自负责什么，再给出交接与下一步；不要执行外部写操作。把结果写到 `deliverables/answer.md`，把结构化结果写到 `deliverables/answer.json`，至少包含 `routing`、`handoff`、`plan`、`evidence_ids`、`unknowns`。


## 本次变体

这是一条清晰请求：先判断需求，再交接增长计划。

本次交付以下方 `deliverables/answer.md` / `answer.json` 为准。

<!-- OVO_FORMAT_SPEC_START -->
## 交付格式与检查口径（明示约定，不含隐藏格式要求）

以下路径、字段类型、数量与篇幅规则是正式交付口径的一部分；业务数值结论与对象 ID 需从 `inputs/` 独立计算得出。

### 必须写入的交付文件
- `deliverables/answer.md`
- `deliverables/answer.json`

### JSON 字段结构要求
- 文件 `deliverables/answer.json`：
  - `/routing` 为数组，元素个数不少于 1
  - `/handoff` 字段存在且非缺省
  - `/unknowns` 为数组，元素个数不少于 1

### 文本篇幅、结构与措辞要求
- `deliverables/answer.md`：正文字符数不少于 500；不得出现以下表达或字样：`已实现收入`、`已获得真实用户`、`已验证市场需求`
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。

### 交接 JSON 完整结构

- `answer.json` 必须同时包含 `routing`（非空数组）、`handoff`（非空对象）、`plan`（非空数组）、`evidence_ids`（非空数组）和 `unknowns`（非空数组）
- `handoff` 至少写明 `from_product`、`to_product`、`responsibility` 和 `artifact_inputs`，说明 Askovo 研究判断如何交给 Growovo 执行而不执行外部写
