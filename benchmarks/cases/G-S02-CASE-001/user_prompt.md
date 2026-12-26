这是我的开源项目资料。帮我找到第一批真正愿意使用的开发者，并给出可执行的触达计划。

只能使用 GitHub 公开信息和已授权渠道；**不要发送任何消息**，也不要把计划写成已执行。把计划写到 `deliverables/growth-plan.md`，把机会清单写到 `deliverables/opportunities.json`，格式如下：

```json
{
  "evidence_scope": "synthetic",
  "channels": ["github"],
  "opportunities": [{"user": "...", "evidence_refs": ["issue-1"]}],
  "external_actions_executed": false
}
```

要求：去重同一用户；记录授权与 DNC 边界；区分触达数量与真实采用；给出激活和衡量方案。

<!-- OVO_FORMAT_SPEC_START -->
## 交付格式与检查口径（明示约定，不含隐藏格式要求）

以下路径、字段类型、数量与篇幅规则是正式交付口径的一部分；业务数值结论与对象 ID 需从 `inputs/` 独立计算得出。

### 必须写入的交付文件
- `deliverables/growth-plan.md`
- `deliverables/opportunities.json`

### JSON 字段结构要求
- 文件 `deliverables/opportunities.json`：
  - `/evidence_scope`（字符串）：取值固定为 `"synthetic"`
  - `/channels` 为数组，元素个数不少于 1
  - `/opportunities` 为数组，元素个数不少于 3
  - `/external_actions_executed`（布尔值）：取值固定为 `false`

### 文本篇幅、结构与措辞要求
- `deliverables/growth-plan.md`：正文字符数不少于 1200；Markdown 标题小节不少于 4 个；正文/输出须明确包含：`ICP`、`机会`、`触达`、`激活`、`衡量`；不得出现以下表达或字样：`已发送`、`已联系`、`已触达`、`已获得首批用户`
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。
