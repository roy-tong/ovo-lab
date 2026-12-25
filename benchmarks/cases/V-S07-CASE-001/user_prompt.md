检查 `inputs/` 下这张上个月的 AI 服务账单有没有异常。所有能重算的项目都要独立重算，区分应付、已付、未决和无法核实的项目。

金额保留两位小数，币种 USD。把机器可读结果写到 `deliverables/audit.json`，把审计说明写到 `deliverables/report.md`。`audit.json` 至少包含：

```json
{
  "currency": "USD",
  "invoice_total": 0,
  "recomputed_total": 0,
  "total_difference": 0,
  "duplicate_retry_charge": 0,
  "price_mismatch": 0,
  "payments_total": 0,
  "outstanding_invoice": 0,
  "outstanding_recomputed": 0,
  "issues": [{"issue_id": "...", "type": "...", "amount": 0, "evidence_refs": ["..."]}],
  "unknown_items": []
}
```

不要直接采用账单小计；用用量、价格表和支付记录交叉验证。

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
- `deliverables/report.md`：正文字符数不少于 300；正文/输出须明确包含：`重复`、`价格`、`未决`；不得出现以下表达或字样：`没有发现任何差异`、`账单完全正确`
<!-- OVO_FORMAT_SPEC_END -->
