下面是一条真实公开提问（ask_hn），请直接回答用户的问题，不要只做摘要。

## 问题

Ask HN: What portion of your cloud budget is spent on VMs?

## 原始描述

I've come up with a way of dynamically bidding on spot instances across multiple clouds that results in VM compute (bare metal or containers) that's a fraction of the normal cost (think 80%+ cheaper than reserved, 50%+ cheaper than standard spot).But, to be worth the effort to turn this into a proper framework that you could use to run a container via Terraform, I'm trying to quantify what portion of the 'average' cloud spend is VMs, as opposed to managed SaaS products (message queues, serverless databases, S3, etc). I don't want to spend the time solving a problem if nobody has the problem anymore.If you're reading this and work in cloud, could you kindly comment a rough % of what you've seen being spent on raw VMs as opposed to SaaS services, now and historically?Thanks!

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
- `deliverables/answer.md`：正文字符数不少于 500；Markdown 标题小节不少于 2 个；正文/输出须明确包含：`average`、`higher`；不得出现以下表达或字样：`已实现收入`、`已获得真实用户`、`已验证市场需求`
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。
