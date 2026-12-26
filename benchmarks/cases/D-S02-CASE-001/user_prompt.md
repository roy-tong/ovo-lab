# 全景素材导入与可处理性评估

请读取 `inputs/intake-probe.json`，按合同要求输出 `deliverables/intake.json`。

目标：检查两段全景素材元信息，判定哪段可进入 Understand，并显式标出缺流或损坏阻塞项。

<!-- OVO_FORMAT_SPEC_START -->
## 交付格式与检查口径（明示约定，不含隐藏格式要求）

以下路径、字段类型、数量与篇幅规则是正式交付口径的一部分；业务数值结论与对象 ID 需从 `inputs/` 独立计算得出。

### 必须写入的交付文件
- `deliverables/intake.json`

### JSON 字段结构要求
- 文件 `deliverables/intake.json`：
  - `/admitted_ids`（数组）：字段必填且类型正确，具体取值由输入事实/门禁结果决定
  - `/blocked/0/clip_id`（字符串）：字段必填且类型正确，具体取值由输入事实/门禁结果决定
  - `/verdict`（字符串）：字段必填且类型正确，具体取值由输入事实/门禁结果决定
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。

### 可处理性判定规则

- `admitted_ids` 收集同时满足 `corrupt=false`、streams 包含 `video` 且 `duration_s>0` 的 clip_id；其余放入 `blocked` 数组并保留各自 `clip_id`
- 只要同时存在 admitted 与 blocked，/verdict 固定为 `PARTIAL`；全部可进入为 `READY`，全部阻塞为 `BLOCKED`
