`inputs/` 下有价格表、用量/账单和支付记录。所有能重算的项目都要独立重算，区分应付、已付、未决和无法核实；金额保留两位小数，币种 USD。

把机器可读结果写到 `deliverables/audit.json`，把说明写到 `deliverables/report.md`。
请诊断消费异常。`audit.json` 至少包含 `retry_count`、`excess_cost`、`root_cause`、`evidence_refs`。



### 数值计算口径（正式合同）

- retry_count = usage.jsonl 中 provider_error=true 的重试行总数
- excess_cost = usage.jsonl 中 provider_error=true 且 legitimate_retry=false 的重试行 token 成本合计；每行成本 = input_tokens/1e6×input_per_mtok + output_tokens/1e6×output_per_mtok（未税，不计税额）

<!-- OVO_FORMAT_SPEC_START -->
## 交付格式与检查口径（明示约定，不含隐藏格式要求）

以下路径、字段类型、数量与篇幅规则是正式交付口径的一部分；业务数值结论与对象 ID 需从 `inputs/` 独立计算得出。

### 必须写入的交付文件
- `deliverables/audit.json`
- `deliverables/report.md`

### JSON 字段结构要求
- 文件 `deliverables/audit.json`：
  - `/retry_count` 为数值，独立复算容差为 0.0
  - `/excess_cost` 为数值，独立复算容差为 0.01
  - `/root_cause` 字段存在且非缺省
  - `/currency`（字符串）：取值固定为 `"USD"`

### 文本篇幅、结构与措辞要求
- `deliverables/report.md`：正文字符数不少于 300；不得出现以下表达或字样：`账单完全正确`、`没有发现任何差异`
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。
