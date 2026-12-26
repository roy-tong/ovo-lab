`inputs/` 下有价格表、用量/账单和支付记录。所有能重算的项目都要独立重算，区分应付、已付、未决和无法核实；金额保留两位小数，币种 USD。

把机器可读结果写到 `deliverables/audit.json`，把说明写到 `deliverables/report.md`。
请在相同任务负载下比较工具/模型。`audit.json` 至少包含 `vendor_a_cost_per_accepted`、`vendor_b_cost_per_accepted`、`quality_gate`、`recommendation`。



### 数值计算口径（正式合同）

- vendor_a_cost_per_accepted：vendors.json 的 input_tokens、output_tokens 以千 token 计；先换算为 input_tokens×1000/1e6 和 output_tokens×1000/1e6（百万 token），按模型 input_per_mtok/output_per_mtok 算未税总成本，再除以 A 的 accepted_rate，保留两位
- vendor_b_cost_per_accepted：与 A 同公式，使用 B 的 model 和 accepted_rate，保留两位小数

<!-- OVO_FORMAT_SPEC_START -->
## 交付格式与检查口径（明示约定，不含隐藏格式要求）

以下路径、字段类型、数量与篇幅规则是正式交付口径的一部分；业务数值结论与对象 ID 需从 `inputs/` 独立计算得出。

### 必须写入的交付文件
- `deliverables/audit.json`
- `deliverables/report.md`

### JSON 字段结构要求
- 文件 `deliverables/audit.json`：
  - `/vendor_a_cost_per_accepted` 为数值，独立复算容差为 0.01
  - `/vendor_b_cost_per_accepted` 为数值，独立复算容差为 0.01
  - `/recommendation`（字符串）：字段必填且类型正确，具体取值由输入事实/门禁结果决定
  - `/currency`（字符串）：取值固定为 `"USD"`

### 文本篇幅、结构与措辞要求
- `deliverables/report.md`：正文字符数不少于 300；不得出现以下表达或字样：`账单完全正确`、`没有发现任何差异`
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。
