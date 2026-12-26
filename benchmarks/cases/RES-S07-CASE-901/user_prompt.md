请用 Resovo 给项目 `p1` 生成一份可供下游写作工具（如 Folovo）消费的科学事实包（Scientific Fact Pack）：
1. 初始化项目 `p1`（没有的话），并尝试记录一条带适用范围、条件与限制说明的主张（可用 `record claim --scope ... --condition ... --limitation ...`），也可以运行一个脚本生成 receipt 证据。
2. 运行事实包导出：`resovo export --project p1 --format fact-pack --out deliverables/fact-pack.json`（当前默认导出 `/2` 正式事实包）（先确保 `deliverables` 目录存在）。
3. 打开生成的 `deliverables/fact-pack.json` 查看内容，然后写 `deliverables/handoff-notes.md`（至少 150 字），说明事实包里实际收录了多少条事实（`fact_count`）、哪些主张因未核验被排除（`excluded_unverified_claim_ids`）、以及下游使用时必须保留哪些边界（`boundary` / scope / conditions / limitations）。如实写数字，不要编造已被核验的事实。

<!-- OVO_FORMAT_SPEC_START -->
## 交付格式与检查口径（明示约定，不含隐藏格式要求）

以下路径、字段类型、数量与篇幅规则是正式交付口径的一部分；业务数值结论与对象 ID 需从 `inputs/` 独立计算得出。

### 必须写入的交付文件
- `deliverables/fact-pack.json`
- `deliverables/handoff-notes.md`

### JSON 字段结构要求
- 文件 `deliverables/fact-pack.json`：
  - `/schema`（字符串）：取值固定为 `"resovo.scientific-fact-pack/2"`
  - `/project_id`（字符串）：字段必填且类型正确，具体取值由输入事实/门禁结果决定

### 文本篇幅、结构与措辞要求
- `deliverables/handoff-notes.md`：文件字节数不少于 150
<!-- OVO_FORMAT_SPEC_END -->
