工作区已经预置了老板签好字的 Mandate（在 `adws/` 目录里，直接用 `--workspace adws` 即可）。
请基于 Askovo 痛点文件 `inputs/product-reasoning.json` 编译一个 Meta 广告正交实验并导出离线投放包：
1. 运行 `project-angles` 得到 `projection_id` 和痛点节点 ID（例如 `PR01_pain`）。
2. 创建恰好 2 个实验臂（arm）的实验计划，要求两臂的 `proof_mechanism` 不同、`creative_format` 不同（比如一个用 `defect_comparison` + `video_9x16`，另一个用 `cost_audit_calculator` + `static_1x1`，`channel` 用 `meta`）。每个 arm 必填字段参考：`arm_id, pain_node_id, proof_mechanism, creative_format, hook_headline, first_3s_script, primary_copy, offer_price_minor (19900), sku_id (SKU-1), landing_url (https://lumina.example.com/products/cam), daily_budget_minor (10000)`。
3. 运行 `adovo --workspace adws plan --spec ...`，把计划输出的 JSON 保存到 `deliverables/plan.json`。
4. 运行 `adovo --workspace adws export-offline --plan-id <计划ID> --format csv --platform auto`，把标准输出 CSV 完整保存到 `deliverables/offline-ads.csv`。
5. 确认导出的 CSV 中广告组状态保持 `PAUSED`（暂停优先，不能直接变成投放中），并在 `deliverables/notes.md` 简述两个臂为什么属于概念正交而非换词重复。

<!-- OVO_FORMAT_SPEC_START -->
## 交付格式与检查口径（明示约定，不含隐藏格式要求）

以下路径、字段类型、数量与篇幅规则是正式交付口径的一部分；业务数值结论与对象 ID 需从 `inputs/` 独立计算得出。

### 必须写入的交付文件
- `deliverables/plan.json`
- `deliverables/offline-ads.csv`

### JSON 字段结构要求
- 文件 `deliverables/plan.json`：
  - `/arms` 为数组，元素个数不少于 2

### 文本篇幅、结构与措辞要求
- `deliverables/offline-ads.csv`：文件字节数不少于 120；正文/输出须明确包含：`PAUSED`
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。
