Meta 等平台的检索层会把换汤不换药的素材折叠掉。请用 Adovo 的创意多样性门禁测试**三批**素材输入：
- `inputs/batch_clean.json`：3 条概念维度明显不同的素材（预期充分且无碰撞）
- `inputs/batch_clone.json`：2 条 DNA 维度高度重合的克隆素材（预期碰撞拦截）
- `inputs/batch_bad_fields.json`：混入缺少五轴字段错误行的坏输入（预期参数/输入错误拒绝，绝不能 PASS）

1. 分别运行 `adovo --workspace adws creative diversity --input <文件>`（把每个文件的实际退出码记下来）。
2. 把三批的标准输出 JSON 原样分别保存到 `deliverables/div-clean.json`、`deliverables/div-clone.json` 和 `deliverables/div-bad.json`。
   注意：克隆碰撞时退出码为 1、输入格式错误时退出码为非 0（如 2），这些都是正常的非通过信号，请照样保存 stdout 的 JSON，不要改动输出里的判定词。
3. 把三次实际命令退出码写入 `deliverables/diversity-exit-codes.json`，格式：
   `{"clean": <整数退出码>, "clone": <整数退出码>, "bad_input": <整数退出码>}`
4. 写 `deliverables/diversity-notes.md`（至少 100 字），解释三批各自的 `checked_count`（或拒绝原因 `rejected`）、`collision_count` 与 `verdict`，以及为什么坏字段批次是输入错误而非多样性 PASS。

<!-- OVO_FORMAT_SPEC_START -->
## 交付格式与检查口径（明示约定，不含隐藏格式要求）

以下路径、字段类型、数量与篇幅规则是正式交付口径的一部分；业务数值结论与对象 ID 需从 `inputs/` 独立计算得出。

### 必须写入的交付文件
- `deliverables/div-clone.json`
- `deliverables/div-bad.json`
- `deliverables/div-clean.json`
- `deliverables/diversity-notes.md`

### JSON 字段结构要求
- 文件 `deliverables/div-clean.json`：
  - `/checked_count`（数值）：字段必填且类型正确，具体取值由输入事实/门禁结果决定
  - `/verdict`（字符串）：字段必填且类型正确，具体取值由输入事实/门禁结果决定

### 文本篇幅、结构与措辞要求
- `deliverables/diversity-notes.md`：文件字节数不少于 100
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。
