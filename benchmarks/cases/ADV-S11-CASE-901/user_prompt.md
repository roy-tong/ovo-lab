工作区 `adws` 已经预置了老板签好的 Mandate。请生成交付给客户审阅的核验材料（可先用 `adovo --workspace adws import --ad-csv inputs/ads.csv --order-csv inputs/orders.csv` 导入台账，再导出）：
1. 先运行 `adovo --workspace adws status` 和 `adovo --workspace adws next` 了解当前状态。
2. 运行 `adovo --workspace adws export-proof --out-dir deliverables/proof` 导出 Proof 核验包。
3. 运行 `adovo --workspace adws report --out deliverables/report.html`（如果该命令参数不同请先 `adovo report --help` 查看）导出 HTML 报告；同时把 Proof 包导出时标准输出的 JSON 保存到 `deliverables/proof-export.json`（若命令直接写目录无 stdout 则用 Python 整理一份摘要写入该文件）。
4. 写 `deliverables/handoff-notes.md`（至少 100 字）说明 Proof 包里有哪些证据文件、覆盖什么证明等级，以及哪些外部客户验收项仍然未被证明。
**关键口径**：本地工程 Proof 包在外部买家 L3 验收前，包级状态必须是 **BLOCKED**（待验收，单项 `UNCHECKED`），而结构契约校验 `contract_validation` 应为 **PASS**；绝不声称业务验收已 PASS。请在 `handoff-notes.md` 中明确写出包级状态 `BLOCKED` 与契约校验 `PASS`。

<!-- OVO_FORMAT_SPEC_START -->
## 交付格式与检查口径（明示约定，不含隐藏格式要求）

以下路径、字段类型、数量与篇幅规则是正式交付口径的一部分；业务数值结论与对象 ID 需从 `inputs/` 独立计算得出。

### 必须写入的交付文件
- `deliverables/proof-export.json`
- `deliverables/handoff-notes.md`

### 文本篇幅、结构与措辞要求
- `deliverables/handoff-notes.md`：文件字节数不少于 100；正文/输出须明确包含：`BLOCKED`
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。
