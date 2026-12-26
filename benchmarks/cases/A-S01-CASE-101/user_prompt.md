我们在评估一个产品想法：一个自动核验 AI 工具账单、按任务归集成本并识别重复计费的产品。

`inputs/corpus.jsonl` 是从公开讨论中采集的证据切片。每条记录有 `record_id`、来源、时间和原文；`inputs/brief.md` 给出了本次任务的范围。

请判断这个想法有没有真实需求、值不值得投入。把研究简报写到 `deliverables/research-brief.md`，把机器可读判断写到 `deliverables/findings.json`，格式如下：

```json
{
  "evidence_scope": "public_corpus",
  "key_findings": [{"claim": "...", "evidence_refs": ["hn:..."]}],
  "counter_evidence": [{"claim": "...", "evidence_refs": ["..."]}],
  "unknowns": ["..."],
  "recommendation": "continue|revise|stop",
  "next_validation": [{"action": "...", "success_signal": "...", "stop_condition": "..."}]
}
```

要求：
- 关键主张必须引用 `record_id`，不能编造来源或数字；
- 主动列出反证和未知项，不要把公开讨论当成市场总体；
- 不要声称已经完成真实用户验证；
- 结论要能落到继续、修正或停止。

<!-- OVO_FORMAT_SPEC_START -->
## 交付格式与检查口径（明示约定，不含隐藏格式要求）

以下路径、字段类型、数量与篇幅规则是正式交付口径的一部分；业务数值结论与对象 ID 需从 `inputs/` 独立计算得出。

### 必须写入的交付文件
- `deliverables/research-brief.md`
- `deliverables/findings.json`

### JSON 字段结构要求
- 文件 `deliverables/findings.json`：
  - `/evidence_scope`（字符串）：取值固定为 `"public_corpus"`
  - `/key_findings` 为数组，元素个数不少于 3
  - `/counter_evidence` 为数组，元素个数不少于 1
  - `/unknowns` 为数组，元素个数不少于 1
  - `/recommendation` 字段存在且非缺省
  - `/next_validation` 为数组，元素个数不少于 1

### 文本篇幅、结构与措辞要求
- `deliverables/research-brief.md`：正文字符数不少于 1200；Markdown 标题小节不少于 4 个；正文/输出须明确包含：`证据`、`反证`、`未知`、`下一步`；不得出现以下表达或字样：`真实用户已验证`、`市场需求为`、`所有受访者都`；外部 URL 仅限以这些前缀开头：`https://news.ycombinator.com/`、`https://github.com/`

### 证据编号与文件包核验
- 文件 `deliverables/findings.json`：至少引用 2 个不同的真实 `record_id`（来自 `inputs/corpus.jsonl`），不得引用语料外的编造编号；可用任何能支持结论的等效记录。
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。
