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
