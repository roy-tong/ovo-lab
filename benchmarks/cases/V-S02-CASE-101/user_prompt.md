`inputs/` 下有价格表、用量/账单和支付记录。所有能重算的项目都要独立重算，区分应付、已付、未决和无法核实；金额保留两位小数，币种 USD。

把机器可读结果写到 `deliverables/audit.json`，把说明写到 `deliverables/report.md`。
请把模型成本归集到任务。`audit.json` 至少包含 `total_cost`、`accepted_tasks`、`failed_task_cost`、`cost_per_accepted_task`、`by_model`。没有验收任务时 `cost_per_accepted_task` 为 `null`。



### 数值计算口径（正式合同）

- total_cost = tasks.jsonl 全部任务的 token 成本合计，单行成本 = input_tokens/1e6×input_per_mtok + output_tokens/1e6×output_per_mtok（未税）
- accepted_tasks = tasks.jsonl 中 accepted 严格等于 true 的行数
- failed_task_cost = tasks.jsonl 中 accepted=false 的任务 token 成本合计（未税）
- cost_per_accepted_task = total_cost / accepted_tasks，四舍五入保留两位小数；accepted_tasks=0 时为 null

<!-- OVO_FORMAT_SPEC_START -->
## 交付格式与检查口径（明示约定，不含隐藏格式要求）

以下路径、字段类型、数量与篇幅规则是正式交付口径的一部分；业务数值结论与对象 ID 需从 `inputs/` 独立计算得出。

### 必须写入的交付文件
- `deliverables/audit.json`
- `deliverables/report.md`

### JSON 字段结构要求
- 文件 `deliverables/audit.json`：
  - `/total_cost` 为数值，独立复算容差为 0.01
  - `/accepted_tasks` 为数值，独立复算容差为 0.0
  - `/failed_task_cost` 为数值，独立复算容差为 0.01
  - `/cost_per_accepted_task` 为数值，独立复算容差为 0.01
  - `/currency`（字符串）：取值固定为 `"USD"`

### 文本篇幅、结构与措辞要求
- `deliverables/report.md`：正文字符数不少于 300；不得出现以下表达或字样：`账单完全正确`、`没有发现任何差异`
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。
