请基于 `inputs/` 下的价格、用量或账单夹具完成本场景审计。金额保留两位小数，区分应付、已付、未决和无法核实；未知不得当零。

把机器可读结果写到 `deliverables/audit.json`，说明写到 `deliverables/report.md`。

<!-- OVO_FORMAT_SPEC_START -->
## 交付格式与检查口径（明示约定，不含隐藏格式要求）

以下路径、字段类型、数量与篇幅规则是正式交付口径的一部分；业务数值结论与对象 ID 需从 `inputs/` 独立计算得出。

### 必须写入的交付文件
- `deliverables/audit.json`
- `deliverables/report.md`

### JSON 字段结构要求
- 文件 `deliverables/audit.json`：
  - `/currency`（字符串）：取值固定为 `"USD"`
  - `/unknown_items` 为数组，元素个数不少于 1

### 文本篇幅、结构与措辞要求
- `deliverables/report.md`：正文字符数不少于 300；不得出现以下表达或字样：`账单完全正确`、`没有发现任何差异`
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。
