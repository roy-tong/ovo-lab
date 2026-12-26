下面是一条真实公开提问（ask_hn），请直接回答用户的问题，不要只做摘要。

## 问题

Ask HN: Validate a Product Idea for a Social Cause

## 原始描述

The last week was exceptional for me, I took up the 7 day, 7 pay-it-forward tasks challenge and have shared my experience here - https://medium.com/@YourProductGuy/the-joy-of-giving-da976e9b7a13Now, I want to take this a step further:How about a uber-type model (though not on-demand to start with) where we can connect A to B, ie. those in need of food to places where there is excess?What do you'll think about this? What might be the challenges?Malnutrition is a huge problem in countries like mine (India) and I think this will be a step in trying to solve this problem. Did an offline validation with 3 cafes here and it seemed to work. Want to try reaching out to more now and need help building with a website for credibility and put out testimonials as well as reach out to volunteers, organisations and raise funds.Non-techie here, so anyone got a weekend to spare?Thanks again :)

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
  - `/assumptions` 为数组，元素个数不少于 1
  - `/unknowns` 为数组，元素个数不少于 1

### 文本篇幅、结构与措辞要求
- `deliverables/answer.md`：正文字符数不少于 500；Markdown 标题小节不少于 2 个；正文/输出须明确包含：`Indonesia`、`courier`；不得出现以下表达或字样：`已实现收入`、`已获得真实用户`、`已验证市场需求`
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。
