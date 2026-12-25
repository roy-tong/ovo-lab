请用 Resovo 给研究项目 `p1` 建立基线并量化后续进展：
1. 初始化项目 `p1`（标题自定），记录主张 `C1`（类型 `hypothesis`），然后创建第一个检查点（label 填 `baseline`）。
2. 再记录第二条主张 `C2`（类型 `empirical`，statement 自定），然后创建第二个检查点（label 填 `after-evidence`）。只创建这 2 个检查点。
3. 运行 `resovo checkpoint list --project p1` 和 `resovo progress --project p1`，把 `checkpoint list` 的标准输出保存到 `deliverables/checkpoints.json`，把 `progress` 的标准输出 JSON 保存到 `deliverables/progress.json`。
4. 写 `deliverables/progress.md`（至少 100 字），解释这次对比衡量了什么变化（如知识/主张进展），为什么不等于论文整体已具备投稿条件。

<!-- OVO_FORMAT_SPEC_START -->
## 交付格式与检查口径（明示约定，不含隐藏格式要求）

以下路径、字段类型、数量与篇幅规则是正式交付口径的一部分；业务数值结论与对象 ID 需从 `inputs/` 独立计算得出。

### 必须写入的交付文件
- `deliverables/progress.json`
- `deliverables/progress.md`

### JSON 字段结构要求
- 文件 `deliverables/progress.json`：
  - `/schema`（字符串）：取值固定为 `"resovo.progress-report/1"`

### 文本篇幅、结构与措辞要求
- `deliverables/progress.md`：文件字节数不少于 100
<!-- OVO_FORMAT_SPEC_END -->
