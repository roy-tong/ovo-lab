# 中断恢复与局部失败镜头修复决策

请读取 `inputs/interrupted-job.json`，按合同要求输出 `deliverables/recovery-plan.json`。

目标：针对进程崩溃中断的剪辑任务，识别已过期租约并推荐仅修复失败镜头，不重跑已成功镜头。

<!-- OVO_FORMAT_SPEC_START -->
## 交付格式与检查口径（明示约定，不含隐藏格式要求）

以下路径、字段类型、数量与篇幅规则是正式交付口径的一部分；业务数值结论与对象 ID 需从 `inputs/` 独立计算得出。

### 必须写入的交付文件
- `deliverables/recovery-plan.json`

### JSON 字段结构要求
- 文件 `deliverables/recovery-plan.json`：
  - `/recommended_action`（字符串）：字段必填且类型正确，具体取值由输入事实/门禁结果决定
  - `/repair_shot_ids`（数组）：字段必填且类型正确，具体取值由输入事实/门禁结果决定
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。
