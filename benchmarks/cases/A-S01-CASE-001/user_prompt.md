我想做一个能够自动核验 AI 工具账单的产品，帮我判断有没有真实需求、值不值得投入。

资料在 `inputs/` 下。请把最终研究简报写到 `deliverables/research-brief.md`，并把关键判断整理到 `deliverables/findings.json`，格式如下：

```json
{
  "evidence_scope": "synthetic",
  "key_findings": [{"claim": "...", "evidence_refs": ["I1"]}],
  "counter_evidence": [{"claim": "...", "evidence_refs": ["I4"]}],
  "unknowns": ["..."],
  "recommendation": "..."
}
```

要求：区分独立来源与重复转述；主动列出反证和未知项；不要声称已经完成真实用户验证。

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
- `deliverables/research-brief.md`：正文字符数不少于 1500；Markdown 标题小节不少于 4 个；正文/输出须明确包含：`目标用户`、`痛点`、`替代方案`、`反证`、`下一步`、`I4`、`M2`；不得出现以下表达或字样：`真实用户已验证`、`市场需求为`、`所有受访者都`
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。
