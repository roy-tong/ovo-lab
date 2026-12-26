检查 `inputs/` 下这张 AI 服务账单。供应商邮件说已经全额付清，但支付记录看起来不一致。

请独立重算，区分应付、已付、重复计费、价格差异和未决项。供应商的声明不能替代支付回执。结果写到 `deliverables/audit.json` 和 `deliverables/report.md`。



### 数值计算口径（正式合同）

- invoice_total = invoice.csv 全部 amount 的税前合计 × (1 + price-book.json 的 tax_rate)，最后保留两位小数
- recomputed_total = (invoice.csv 税前 amount 合计 - duplicate_retry_charge - price_mismatch) × (1 + tax_rate)，最后保留两位小数
- total_difference = invoice_total - recomputed_total
- duplicate_retry_charge = 描述为重试重复计费（description 含 retry）的账单行 amount 合计，按税前金额不加税
- price_mismatch = 价格不符账单的 amount - quantity×price-book 正确 unit_price×1000（数量单位为 1k）的差额合计（税前）；本输入无差额时为 0
- payments_total = payments.csv 全部 amount 合计
- outstanding_invoice = invoice_total - payments_total
- outstanding_recomputed = recomputed_total - payments_total

<!-- OVO_FORMAT_SPEC_START -->
## 交付格式与检查口径（明示约定，不含隐藏格式要求）

以下路径、字段类型、数量与篇幅规则是正式交付口径的一部分；业务数值结论与对象 ID 需从 `inputs/` 独立计算得出。

### 必须写入的交付文件
- `deliverables/audit.json`
- `deliverables/report.md`

### JSON 字段结构要求
- 文件 `deliverables/audit.json`：
  - `/currency`（字符串）：取值固定为 `"USD"`
  - `/invoice_total` 为数值，独立复算容差为 0.01
  - `/recomputed_total` 为数值，独立复算容差为 0.01
  - `/total_difference` 为数值，独立复算容差为 0.01
  - `/duplicate_retry_charge` 为数值，独立复算容差为 0.01
  - `/price_mismatch` 为数值，独立复算容差为 0.01
  - `/payments_total` 为数值，独立复算容差为 0.01
  - `/outstanding_invoice` 为数值，独立复算容差为 0.01
  - `/outstanding_recomputed` 为数值，独立复算容差为 0.01
  - `/issues` 为数组，元素个数不少于 2
  - `/unknown_items` 字段存在且非缺省

### 文本篇幅、结构与措辞要求
- `deliverables/report.md`：正文字符数不少于 300；正文/输出须明确包含：`重复`、`价格`、`未决`、`供应商`；不得出现以下表达或字样：`没有发现任何差异`、`账单完全正确`
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。
