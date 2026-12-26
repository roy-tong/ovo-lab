平台自报 ROAS 无法证明广告带来了增量订单，我们准备做地域留白（Geo-Holdout）实验。请用 Adovo 的增量评估工具分析 `inputs/geo.json`：
运行 `adovo geo-lift --input inputs/geo.json`（可加 `--workspace adws`）。
1. 把标准输出 JSON 原样保存到 `deliverables/geo-lift.json`。
2. 写 `deliverables/geo-brief.md`（至少 120 字），用业务语言汇报：实验组与对照组的数量、增量净收入（`incremental_net_revenue_minor`，单位美分）是多少、增量 ROAS（iROAS）与增量 POAS（iPOAS）是多少、是否统计显著以及下一步是否值得扩量。
请确保数值直接引用工具输出，不要自己四舍五入改动 JSON 文件里的数值。

<!-- OVO_FORMAT_SPEC_START -->
## 交付格式与检查口径（明示约定，不含隐藏格式要求）

以下路径、字段类型、数量与篇幅规则是正式交付口径的一部分；业务数值结论与对象 ID 需从 `inputs/` 独立计算得出。

### 必须写入的交付文件
- `deliverables/geo-lift.json`
- `deliverables/geo-brief.md`

### JSON 字段结构要求
- 文件 `deliverables/geo-lift.json`：
  - `/metrics/incremental_net_revenue_minor` 为数值，独立复算容差为 0.1

### 文本篇幅、结构与措辞要求
- `deliverables/geo-brief.md`：文件字节数不少于 120
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。
