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
