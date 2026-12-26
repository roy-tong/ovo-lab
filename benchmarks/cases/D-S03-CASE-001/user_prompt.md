# 全景视角规划与水平锁定约束

请读取 `inputs/spatial-subjects.json`，按合同要求输出 `deliverables/view-plan.json`。

目标：根据空间主体坐标与水平锁定要求，生成符合 FOV 与俯仰角约束的视角计划，并拒绝越界视角。

<!-- OVO_FORMAT_SPEC_START -->
## 交付格式与检查口径（明示约定，不含隐藏格式要求）

以下路径、字段类型、数量与篇幅规则是正式交付口径的一部分；业务数值结论与对象 ID 需从 `inputs/` 独立计算得出。

### 必须写入的交付文件
- `deliverables/view-plan.json`

### JSON 字段结构要求
- 文件 `deliverables/view-plan.json`：
  - `/subject_id`（字符串）：字段必填且类型正确，具体取值由输入事实/门禁结果决定
  - `/horizon_lock`（布尔值）：字段必填且类型正确，具体取值由输入事实/门禁结果决定
  - `/camera/fov_deg`（数值）：字段必填且类型正确，具体取值由输入事实/门禁结果决定
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。

### 视角字段取数规则

- `/subject_id` 取 `inputs/spatial-subjects.json` 中 subjects[0].id；`/horizon_lock` 取输入根字段 horizon_lock
- `/camera/fov_deg` 取输入根字段 `target_fov_deg`（单位为度），不得自行另选一个区间内的数
