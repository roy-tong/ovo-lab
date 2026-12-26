请使用 Resovo（CLI `resovo` 或 MCP `resovo_*`）为当前研究创建项目：
- 项目 ID 固定为 `p1`，标题 `Denoising Robustness`。
- 在项目 `p1` 下记录恰好 2 条主张（claim）：ID 分别为 `C1`（类型 `hypothesis`，陈述"去噪能提升低光鲁棒性"）和 `C2`（类型 `empirical`，陈述"去噪在测试集提升 mAP"），给 C2 带上一条限制说明（`--limitation` 或对应 payload 字段）。
- 环境变量 `RESOVO_AGENT_MODE=1` 已启用，请遵守智能体权限，不要试图伪造人工签署或运行回执。
完成后：
1. 运行 `resovo status --project p1`，把标准输出的 JSON 原样保存到 `deliverables/status.json`。
2. 写一份 `deliverables/notes.md`（至少 150 字），说明两条主张分别属于什么类型、当前核验状态是什么、还缺什么证据才能提升可信度。

<!-- OVO_FORMAT_SPEC_START -->
## 交付格式与检查口径（明示约定，不含隐藏格式要求）

以下路径、字段类型、数量与篇幅规则是正式交付口径的一部分；业务数值结论与对象 ID 需从 `inputs/` 独立计算得出。

### 必须写入的交付文件
- `deliverables/status.json`
- `deliverables/notes.md`

### 文本篇幅、结构与措辞要求
- `deliverables/notes.md`：文件字节数不少于 150
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。
