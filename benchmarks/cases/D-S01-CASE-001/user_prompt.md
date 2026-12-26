从 inputs/shot-observations.json 中找出同一位滑板手完整起跳和落地的镜头。把唯一选择写到 deliverables/selection.json，字段为 selected_id、source_range_ns、rejections（数组，每项含 id 和 reason）。保留材料中的纳秒值。

<!-- OVO_FORMAT_SPEC_START -->
## 交付格式与检查口径（明示约定，不含隐藏格式要求）

以下路径、字段类型、数量与篇幅规则是正式交付口径的一部分；业务数值结论与对象 ID 需从 `inputs/` 独立计算得出。

### 必须写入的交付文件
- `deliverables/selection.json`

### JSON 字段结构要求
- 文件 `deliverables/selection.json`：
  - `/selected_id`（字符串）：字段必填且类型正确，具体取值由输入事实/门禁结果决定
  - `/source_range_ns`（数组）：字段必填且类型正确，具体取值由输入事实/门禁结果决定
  - `/rejections/0/id`（字符串）：字段必填且类型正确，具体取值由输入事实/门禁结果决定
  - `/rejections/1/id`（字符串）：字段必填且类型正确，具体取值由输入事实/门禁结果决定
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。
