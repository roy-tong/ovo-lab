研究中一次实验没能复现预期结论，请把它作为负面研究记忆登记进 Resovo：
1. 初始化项目 `p1`（若没有）并记录 1 个 issue：`resovo record issue --project p1 --type counterexample --severity major --title "扰动后指标回落" --description "对输入加噪后核心指标下降 15%，原假设在该条件下不成立"`。
2. 运行 `resovo memory failures --project p1`，把标准输出 JSON 原样保存到 `deliverables/memory-failures.json`。
3. 运行 `resovo status --project p1`，把标准输出 JSON 原样保存到 `deliverables/status.json`。
4. 写 `deliverables/failure-review.md`（至少 100 字），说明这个问题属于什么类型、为什么这类失败记录对未来选题或推进有价值（不要把它说成已经解决的问题）。

<!-- OVO_FORMAT_SPEC_START -->
## 交付格式与检查口径（明示约定，不含隐藏格式要求）

以下路径、字段类型、数量与篇幅规则是正式交付口径的一部分；业务数值结论与对象 ID 需从 `inputs/` 独立计算得出。

### 必须写入的交付文件
- `deliverables/status.json`
- `deliverables/failure-review.md`

### JSON 字段结构要求
- 文件 `deliverables/status.json`：
  - `/counts/issues_total`（数值）：字段必填且类型正确，具体取值由输入事实/门禁结果决定

### 文本篇幅、结构与措辞要求
- `deliverables/failure-review.md`：文件字节数不少于 100
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。
