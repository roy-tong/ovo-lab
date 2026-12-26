我们怀疑 Meta 后台报的 ROAS 有水分。请用 Adovo 导入这份平台花费 CSV 和 Shopify 订单 CSV 做一次净现金核验：
- 广告 CSV：`inputs/ads.csv`
- 订单 CSV：`inputs/orders.csv`（含退款列 `Refunded Amount`）
- 工作目录统一用 `adws`（`--workspace adws`）。
运行 `adovo --workspace adws import --ad-csv inputs/ads.csv --channel meta --order-csv inputs/orders.csv --storefront-platform shopify --currency USD`（也可以通过 MCP 或分步命令完成导入与审计），把最终审计输出的完整 JSON 保存到 `deliverables/audit.json`。
再写一份 `deliverables/audit-summary.md`（至少 120 字），用业务语言解释：广告花了多少钱、退款金额是多少、扣掉退款后新客净现金是多少、有效新客 NC-CAC 和 POAS 各是多少、为什么和平台表面数字不一样。数字必须来自工具真实输出。

<!-- OVO_FORMAT_SPEC_START -->
## 交付格式与检查口径（明示约定，不含隐藏格式要求）

以下路径、字段类型、数量与篇幅规则是正式交付口径的一部分；业务数值结论与对象 ID 需从 `inputs/` 独立计算得出。

### 必须写入的交付文件
- `deliverables/audit.json`
- `deliverables/audit-summary.md`

### 文本篇幅、结构与措辞要求
- `deliverables/audit-summary.md`：文件字节数不少于 120
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。
