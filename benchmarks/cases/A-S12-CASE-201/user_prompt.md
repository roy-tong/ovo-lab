下面是一条真实公开提问（ask_hn，来源：https://news.ycombinator.com/item?id=26788582）。请直接回答用户的问题，不要只做摘要。

## 问题

Ask HN: What's your willingness to pay for climate change?

## 原始描述

I often hear people say that they would like politicians to do more against climate change. As the next question, I ask them: "what's your individual willingness to pay for that problem" (on a monthly basis). This question often hits them hard and the typical first objection is: "if it's only me, I am not willing to do this." That's a fair point and exactly the kind of problem that kickstarter was made for.So, then I am asking them: "how much would you be willing to spend per month as a climate change subscription if 1,000 or 100,000 or even 10,000,000 million people would join you and the subscription only starts if enough people joined".Would love to hear your thoughts on this!PS: For now, let's not focus on how we spend the money. There are enough potential alternatives and we can figure out the best allocation after we solved the initial funding problem. In the end, this is more about starting a movement where politicians and other decision makers can see that there is a large and growing number of people who are willing to spend their hard-earned money on that problem! This is very different from just lip-service because it's easy to say "I would like the climate to change" but then not put your money where your mouth is.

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
- `deliverables/answer.md`：正文字符数不少于 500；Markdown 标题小节不少于 2 个；正文/输出须明确包含：`benefit`、`analysis`；不得出现以下表达或字样：`已实现收入`、`已获得真实用户`、`已验证市场需求`
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。
