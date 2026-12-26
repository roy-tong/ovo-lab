# 运动规划与时序镜头排序

请读取 `inputs/motion-candidates.json`，按合同要求输出 `deliverables/shot-sequence.json`。

目标：将候选镜头按叙事意图排定 Follow -> Reveal 镜头序列，并拒绝重叠时间戳镜头。

<!-- OVO_FORMAT_SPEC_START -->
## 交付格式与检查口径（明示约定，不含隐藏格式要求）

以下路径、字段类型、数量与篇幅规则是正式交付口径的一部分；业务数值结论与对象 ID 需从 `inputs/` 独立计算得出。

### 必须写入的交付文件
- `deliverables/shot-sequence.json`

### JSON 字段结构要求
- 文件 `deliverables/shot-sequence.json`：
  - `/ordered_shots`（数组）：字段必填且类型正确，具体取值由输入事实/门禁结果决定
  - `/rejected_overlap_ids`（数组）：字段必填且类型正确，具体取值由输入事实/门禁结果决定
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。
