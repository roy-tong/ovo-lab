下面是一条真实公开提问（ask_hn，来源：https://news.ycombinator.com/item?id=876141）。请直接回答用户的问题，不要只做摘要。

## 问题

Ask HN: Please review my startup Wingify - Realtime Conversion Optimization

## 原始描述

Here's my attempt at the elevator pitch: Wingify is the only product suite available aimed at increasing website conversion rates. For optimizing conversions, it provides a single platform to access and deploy techniques such as split testing, behavioral targeting, visitor segmentation, web analytics and funnel analysis. The platform is plug-and-play, hassle-free and comprehensive way of optimizing conversion events of any kind: be it sales, signups, leads, pageviews, etc. In addition to providing technology platform, Wingify also has conversion experts, designers and engineers in house to help its clients in designing and implementing the conversion optimization plan.Here is the link - http://www.wingify.com/

把回答写到 `deliverables/answer.md`，把结构化结果写到 `deliverables/answer.json`，至少包含 `need`、`answer`、`assumptions`、`unknowns`、`evidence_refs`。

要求：给出可执行步骤或代码；说明前提和限制；不要编造 API、价格或错误码；引用你使用的来源。

<!-- OVO_FORMAT_SPEC_START -->
## 交付格式与检查口径（明示约定，不含隐藏格式要求）

以下路径、字段类型、数量与篇幅规则是正式交付口径的一部分；业务数值结论与对象 ID 需从 `inputs/` 独立计算得出。

### 必须写入的交付文件
- `deliverables/answer.md`
- `deliverables/answer.json`

### JSON 字段结构要求
- 文件 `deliverables/answer.json`：
  - `/need` 字段存在且非缺省
  - `/answer` 字段存在且非缺省
  - `/assumptions` 为数组，元素个数不少于 1
  - `/unknowns` 为数组，元素个数不少于 1

### 文本篇幅、结构与措辞要求
- `deliverables/answer.md`：正文字符数不少于 500；Markdown 标题小节不少于 2 个；正文/输出须明确包含：`shorter`、`elevator`；不得出现以下表达或字样：`已实现收入`、`已获得真实用户`、`已验证市场需求`
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。
