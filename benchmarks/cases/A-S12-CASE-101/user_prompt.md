我们在评估一个产品想法：面向法务团队的 AI 合同审阅与风险标注工具。

`inputs/corpus.jsonl` 是从公开讨论中采集的证据切片。每条记录有 `record_id`、来源、时间和原文；`inputs/brief.md` 给出了本次任务的范围。

请设计价格与付费意愿验证，区分声称意愿和真实支付证据。把研究设计写到 `deliverables/pricing-study.md`，把设计参数写到 `deliverables/design.json`，至少包含 `price_points`、`willingness_measure`、`payment_evidence`、`stop_conditions`。不得把购买意向写成收入或已验证支付。

要求：
- 关键主张必须引用 `record_id`，不能编造来源或数字；
- 主动列出反证和未知项，不要把公开讨论当成市场总体；
- 不要声称已经完成真实用户验证；
- 结论要能落到继续、修正或停止。

<!-- OVO_FORMAT_SPEC_START -->
## 交付格式与检查口径（明示约定，不含隐藏格式要求）

以下路径、字段类型、数量与篇幅规则是正式交付口径的一部分；业务数值结论与对象 ID 需从 `inputs/` 独立计算得出。

### 必须写入的交付文件
- `deliverables/design.json`
- `deliverables/pricing-study.md`

### JSON 字段结构要求
- 文件 `deliverables/design.json`：
  - `/price_points` 为数组，元素个数不少于 3
  - `/payment_evidence` 字段存在且非缺省

### 文本篇幅、结构与措辞要求
- `deliverables/pricing-study.md`：正文字符数不少于 600；不得出现以下表达或字样：`真实用户已验证`、`市场需求为`、`所有受访者都`

### 证据编号与文件包核验
- 文件 `deliverables/pricing-study.md`：至少引用 2 个不同的真实 `record_id`（来自 `inputs/corpus.jsonl`），不得引用语料外的编造编号；可用任何能支持结论的等效记录。
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。
