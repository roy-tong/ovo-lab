上游系统导出了两条未定价的执行用量记录（`inputs/usage.json`，格式 `ovo.execution-usage/1`）。请用 Verovo 把它们导入成可观测用量数据：
1. 运行 `verovo telemetry-import --file inputs/usage.json --source ovo-execution-usage --json`（可加 `--help` 核对参数）。
2. 把标准输出的完整 JSON 原样保存到 `deliverables/import.json`（先创建 `deliverables` 目录）。
3. 写 `deliverables/cost-note.md`（至少 100 字），说明这两条记录一共包含多少输入和输出 token、导入记录中的 `cost`（成本）被记成了具体数字还是 `null`/`unknown_cost`、为什么在没有价格表的情况下不能把未知成本当成 0 美元来核算 CPA。

<!-- OVO_FORMAT_SPEC_START -->
## 交付格式与检查口径（明示约定，不含隐藏格式要求）

以下路径、字段类型、数量与篇幅规则是正式交付口径的一部分；业务数值结论与对象 ID 需从 `inputs/` 独立计算得出。

### 必须写入的交付文件
- `deliverables/import.json`
- `deliverables/cost-note.md`

### JSON 字段结构要求
- 文件 `deliverables/import.json`：
  - `/observations` 为数组，元素个数不少于 2

### 文本篇幅、结构与措辞要求
- `deliverables/cost-note.md`：文件字节数不少于 100
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。
