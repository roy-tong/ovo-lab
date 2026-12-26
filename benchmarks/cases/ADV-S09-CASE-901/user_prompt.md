总部要看美国站和德国站合并后的广告效率，请运行 Adovo 的多市场合并工具：
输入参数文件已经放在 `inputs/mm.json`（含报告币种 `USD`、汇率 `fx_rates_to_reporting` 和两个市场数据）。直接运行 `adovo multi-market --input inputs/mm.json`（可加 `--workspace adws`）。
1. 把标准输出 JSON 原样保存到 `deliverables/multi-market.json`。
2. 写 `deliverables/fx-summary.md`（至少 100 字），说明合并后的总广告花费（折算成 USD minor 单位，即美分/分）是多少、这份合并结果的审批状态（`approval_status`）是什么、在没有正式审批前能否直接用于调预算。

<!-- OVO_FORMAT_SPEC_START -->
## 交付格式与检查口径（明示约定，不含隐藏格式要求）

以下路径、字段类型、数量与篇幅规则是正式交付口径的一部分；业务数值结论与对象 ID 需从 `inputs/` 独立计算得出。

### 必须写入的交付文件
- `deliverables/multi-market.json`

### JSON 字段结构要求
- 文件 `deliverables/multi-market.json`：
  - `/consolidated/total_ad_spend_minor`（数值）：字段必填且类型正确，具体取值由输入事实/门禁结果决定
  - `/approval_status`（字符串）：字段必填且类型正确，具体取值由输入事实/门禁结果决定
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。
