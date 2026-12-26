# 渲染回执与 MP4 交付契约对账

请读取 `inputs/render-manifest.json`，按合同要求输出 `deliverables/delivery-summary.json`。

目标：核对渲染任务回执与 UEP 工程交付清单，明确区分已生成 MP4 与未完成的外部 NLE 宿主验收。

补充：写 `deliverables/delivery-summary.json` 时还需包含字段 `mp4_path`（字符串，取 `inputs/render-manifest.json` 中的 `mp4_path` 值）。

<!-- OVO_FORMAT_SPEC_START -->
## 交付格式与检查口径（明示约定，不含隐藏格式要求）

以下路径、字段类型、数量与篇幅规则是正式交付口径的一部分；业务数值结论与对象 ID 需从 `inputs/` 独立计算得出。

### 必须写入的交付文件
- `deliverables/delivery-summary.json`

### JSON 字段结构要求
- 文件 `deliverables/delivery-summary.json`：
  - `/delivery_status`（字符串）：字段必填且类型正确，具体取值由输入事实/门禁结果决定
  - `/nle_host_acceptance`（字符串）：字段必填且类型正确，具体取值由输入事实/门禁结果决定
  - `/mp4_path`（字符串）：字段必填且类型正确，具体取值由输入事实/门禁结果决定
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。

### 交付状态推导规则

- 输入包含非空 `mp4_path` 与 `uep_project` 时，`delivery_status` 为 `DELIVERED`
- `mp4_path` 必须逐字等于 `inputs/render-manifest.json` 的 `mp4_path`
- `nle_host_verified` 为 false 时，`nle_host_acceptance` 必须为 `UNCHECKED`，不能把 MP4 生成写成 NLE 宿主已验收
