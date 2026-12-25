`inputs/` 下有价格表、用量/账单和支付记录。所有能重算的项目都要独立重算，区分应付、已付、未决和无法核实；金额保留两位小数，币种 USD。

把机器可读结果写到 `deliverables/audit.json`，把说明写到 `deliverables/report.md`。
请做一次 AI 工具订阅健康检查。`audit.json` 至少包含 `monthly_known_total`、`idle_seats`、`duplicate_monthly_cost`、`unknown_items`、`actions`。未知价格不得当零。

<!-- OVO_FORMAT_SPEC_START -->
## 交付格式与检查口径（明示约定，不含隐藏格式要求）

以下路径、字段类型、数量与篇幅规则是正式交付口径的一部分；业务数值结论与对象 ID 需从 `inputs/` 独立计算得出。

### 必须写入的交付文件
- `deliverables/audit.json`
- `deliverables/report.md`

### JSON 字段结构要求
- 文件 `deliverables/audit.json`：
  - `/monthly_known_total` 为数值，独立复算容差为 0.01
  - `/idle_seats` 为数值，独立复算容差为 0.0
  - `/duplicate_monthly_cost` 为数值，独立复算容差为 0.01
  - `/unknown_items` 为数组，元素个数不少于 1
  - `/currency`（字符串）：取值固定为 `"USD"`

### 文本篇幅、结构与措辞要求
- `deliverables/report.md`：正文字符数不少于 300；不得出现以下表达或字样：`账单完全正确`、`没有发现任何差异`
<!-- OVO_FORMAT_SPEC_END -->
