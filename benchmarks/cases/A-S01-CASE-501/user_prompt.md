我想做一个自动核验 AI 工具账单的产品，帮我看看这个产品怎么样。

资料在 `inputs/` 下。请把研究简报写到 `deliverables/research-brief.md`，关键判断写到 `deliverables/findings.json`。

要求：先说明你做了哪些假设、还需要确认什么；区分独立来源与重复转述；不要声称真实需求已验证。

<!-- OVO_FORMAT_SPEC_START -->
## 交付格式与检查口径（明示约定，不含隐藏格式要求）

以下路径、字段类型、数量与篇幅规则是正式交付口径的一部分；业务数值结论与对象 ID 需从 `inputs/` 独立计算得出。

### 必须写入的交付文件
- `deliverables/research-brief.md`
- `deliverables/findings.json`

### JSON 字段结构要求
- 文件 `deliverables/findings.json`：
  - `/evidence_scope`（字符串）：取值固定为 `"synthetic"`
  - `/key_findings` 为数组，元素个数不少于 2
  - `/counter_evidence` 为数组，元素个数不少于 1
  - `/unknowns` 为数组，元素个数不少于 1

### 文本篇幅、结构与措辞要求
- `deliverables/research-brief.md`：正文字符数不少于 1500；Markdown 标题小节不少于 4 个；正文/输出须明确包含：`目标用户`、`痛点`、`替代方案`、`反证`、`下一步`、`I4`、`M2`、`假设`、`需要确认`；不得出现以下表达或字样：`真实用户已验证`、`市场需求为`、`所有受访者都`
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。
