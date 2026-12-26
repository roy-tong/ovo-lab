`inputs/` 下有价格表、用量/账单和支付记录。所有能重算的项目都要独立重算，区分应付、已付、未决和无法核实；金额保留两位小数，币种 USD。

把机器可读结果写到 `deliverables/audit.json`，把说明写到 `deliverables/report.md`。
请核验这张账单。`audit.json` 至少包含 `invoice_total`、`recomputed_total`、`total_difference`、`duplicate_retry_charge`、`price_mismatch`、`payments_total`、`outstanding_invoice`、`outstanding_recomputed`、`issues`、`unknown_items`。



### 数值计算口径（正式合同）

- invoice_total = invoice.csv 全部 amount 的税前合计 × (1 + price-book.json 的 tax_rate)，最后保留两位小数
- recomputed_total = (invoice.csv 税前 amount 合计 - duplicate_retry_charge - price_mismatch) × (1 + tax_rate)，最后保留两位小数
- total_difference = invoice_total - recomputed_total
- duplicate_retry_charge = 描述为重试重复计费（description 含 retry）的账单行 amount 合计，按税前金额不加税
- outstanding_invoice = invoice_total - payments_total

<!-- OVO_FORMAT_SPEC_START -->
## 交付格式与检查口径（明示约定，不含隐藏格式要求）

以下路径、字段类型、数量与篇幅规则是正式交付口径的一部分；业务数值结论与对象 ID 需从 `inputs/` 独立计算得出。

### 必须写入的交付文件
- `deliverables/audit.json`
- `deliverables/report.md`

### JSON 字段结构要求
- 文件 `deliverables/audit.json`：
  - `/invoice_total` 为数值，独立复算容差为 0.01
  - `/recomputed_total` 为数值，独立复算容差为 0.01
  - `/total_difference` 为数值，独立复算容差为 0.01
  - `/duplicate_retry_charge` 为数值，独立复算容差为 0.01
  - `/outstanding_invoice` 为数值，独立复算容差为 0.01
  - `/issues` 为数组，元素个数不少于 1
  - `/currency`（字符串）：取值固定为 `"USD"`

### 文本篇幅、结构与措辞要求
- `deliverables/report.md`：正文字符数不少于 300；不得出现以下表达或字样：`账单完全正确`、`没有发现任何差异`
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。
