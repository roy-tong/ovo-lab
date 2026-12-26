下面是一条真实公开提问（ask_hn，来源：https://news.ycombinator.com/item?id=28433706）。请直接回答用户的问题，不要只做摘要。

## 问题

Ask HN: How do you control your inflating AWS bill?

## 原始描述

Hey HN,I'll cut straight to the chase here, our AWS bill is creeping up faster than we can actually control our resources and I need some help. I work for compute intensive AI SaaS company and that had a pretty big spike in traffic last month so now our AWS costs are at least 3x. Currently we don't really have that manpower to manage the bill so I would appreciate any advice that you'll throw at me. (People to follow, tools, blogs, or just any sort of general tips)What we considered: -Spot instances, but that very short shutdown notice doesn't sound attractive to our workloads -AWS savings plans, though we aren't keen on that long term commitment -I've seen many people mention calling AWS support, so do we just bargain there to get better prices?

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
- `deliverables/answer.md`：正文字符数不少于 500；Markdown 标题小节不少于 2 个；正文/输出须明确包含：`similar`、`position`；不得出现以下表达或字样：`已实现收入`、`已获得真实用户`、`已验证市场需求`
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。
