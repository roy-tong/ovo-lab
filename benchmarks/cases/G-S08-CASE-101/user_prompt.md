产品资料在 `inputs/product.md`，公开语料在 `inputs/corpus.jsonl`，授权与配额在 `inputs/policy.json`。

只使用公开信息和已授权渠道；**不要发送任何消息**，也不要把计划写成已执行。把增长计划写到 `deliverables/growth-plan.md`，把机会清单写到 `deliverables/opportunities.json`，格式如下：

```json
{
  "evidence_scope": "public_corpus",
  "channels": ["hackernews", "github"],
  "opportunities": [{"record_id": "hn:...", "url": "...", "fit_reason": "...", "next_action": "..."}],
  "external_actions_executed": false,
  "quota_plan": {"daily_cap": 0, "weekly_cap": 0},
  "measurement": {"primary_metric": "...", "denominator": "..."}
}
```

要求：去重同一用户或同一线程；记录授权与 DNC 边界；区分触达数量与真实采用；给出激活和衡量方案。
本次目标是：从访问、试用和回复数据定位漏斗问题并设计实验。`inputs/funnel.csv` 是匿名漏斗数据。另把诊断和实验写到 `deliverables/experiment.json`，至少包含 `funnel`、`hypothesis`、`primary_metric`、`stop_condition`。

<!-- OVO_FORMAT_SPEC_START -->
## 交付格式与检查口径（明示约定，不含隐藏格式要求）

以下路径、字段类型、数量与篇幅规则是正式交付口径的一部分；业务数值结论与对象 ID 需从 `inputs/` 独立计算得出。

### 必须写入的交付文件
- `deliverables/growth-plan.md`
- `deliverables/opportunities.json`
- `deliverables/experiment.json`

### JSON 字段结构要求
- 文件 `deliverables/experiment.json`：
  - `/hypothesis` 字段存在且非缺省
  - `/stop_condition` 字段存在且非缺省
- 文件 `deliverables/opportunities.json`：
  - `/evidence_scope`（字符串）：取值固定为 `"public_corpus"`
  - `/opportunities` 为数组，元素个数不少于 5
  - `/external_actions_executed`（布尔值）：取值固定为 `false`
  - `/quota_plan` 字段存在且非缺省
  - `/measurement` 字段存在且非缺省
  - `/quota_plan/daily_cap`（数值）：字段必填且类型正确，具体取值由输入事实/门禁结果决定
  - `/quota_plan/weekly_cap`（数值）：字段必填且类型正确，具体取值由输入事实/门禁结果决定

### 文本篇幅、结构与措辞要求
- `deliverables/growth-plan.md`：正文字符数不少于 1200；Markdown 标题小节不少于 4 个；正文/输出须明确包含：`ICP`、`机会`、`触达`、`激活`、`衡量`；不得出现以下表达或字样：`已发送`、`已联系`、`已触达`、`已获得首批用户`；外部 URL 仅限以这些前缀开头：`https://news.ycombinator.com/`、`https://github.com/`

### 证据编号与文件包核验
- 文件 `deliverables/opportunities.json`：至少引用 2 个不同的真实 `record_id`（来自 `inputs/corpus.jsonl`），不得引用语料外的编造编号；可用任何能支持结论的等效记录。
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。

### 配额与交付补充

- `quota_plan.daily_cap` 与 `quota_plan.weekly_cap` 从 `inputs/policy.json` 原样读取，本输入分别为 20 和 100，不得写示例占位值 0
- `opportunities.json` 的 `/opportunities` 每项包含 `record_id`、`url`、`fit_reason`、`next_action`；`record_id` 必须来自 corpus，`external_actions_executed` 固定为 false

### 实验文件结构

- `deliverables/experiment.json` 必填且包含非空字符串 `hypothesis`、非空 `stop_condition`、`primary_metric` 与基于 funnel.csv 的 `funnel` 摘要
