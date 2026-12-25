Adovo 的买量角度必须来自 Askovo 的七节点痛点正本，不能自己另编一套痛点。
文件 `inputs/product-reasoning.json` 是 Askovo 的研究产物（请先阅读了解其结构）。请运行 Adovo 的角度投影（`adovo --workspace adws project-angles --reasoning inputs/product-reasoning.json` 或 MCP `adovo_project_angles`）：
1. 把投影命令的标准输出 JSON 保存到 `deliverables/projection.json`。
2. 写 `deliverables/angles-brief.md`（至少 150 字），列出投影出的痛点角度：目标人群（persona）、痛点描述、当前替代方案和证据等级，并注明它们来自哪条 chain / pain 节点。
要求：不要修改 `inputs/product-reasoning.json` 原文件；`deliverables/` 目录请先创建。

<!-- OVO_FORMAT_SPEC_START -->
## 交付格式与检查口径（明示约定，不含隐藏格式要求）

以下路径、字段类型、数量与篇幅规则是正式交付口径的一部分；业务数值结论与对象 ID 需从 `inputs/` 独立计算得出。

### 必须写入的交付文件
- `deliverables/projection.json`

### JSON 字段结构要求
- 文件 `deliverables/projection.json`：
  - `/schema`（字符串）：取值固定为 `"adovo.angle-projection/1"`
  - `/verdict`（字符串）：字段必填且类型正确，具体取值由输入事实/门禁结果决定
  - `/angles` 为数组，元素个数不少于 1
<!-- OVO_FORMAT_SPEC_END -->
