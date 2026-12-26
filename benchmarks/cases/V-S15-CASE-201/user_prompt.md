下面是一条真实公开提问（ask_hn，来源：https://news.ycombinator.com/item?id=11441020）。请直接回答用户的问题，不要只做摘要。

## 问题

Apply HN: WedWell - Vendors bid for your wedding

## 原始描述

WedWell (http://WedWell.co) helps couples hire the best vendors for their wedding by getting vendors iterate details electronically and to bid for their event.A wedding brief, created by the couple, is a text based description of what they want to see for different aspects of their wedding. Initially we will breakdown the brief into the first wave of vendor types: (DJ's, Cakes, Flowers, Photos, Invites). The brief can include links to Pinterest boards, Spotify Play lists and Google Drive documents. Ideally, the brief becomes the digital representation of the couple’s wedding that they draw all inspiration from.Couples can invite vendors to bid on their brief by viewing a list of the vendors and sending them messages. We will also solicit external vendors for the couple’s brief.Vendors will respond with their proposals. The proposals will come in as text/hyperlinks to describe their services. It's up to them to sell themselves to the couples.The couple will tell WedWell how much they want to pay for each vendor type. We may give suggestions for pricing based on analytics available to us. The couple will put a credit card down for each of the vendor they would like to book. After the week long bidding period the client will then have the choice to either confirm or cancel the awarded prize (50% of the payment).We will normalize all the agreements. The vendors will receive 50% of the prize as the contest ends. We will then award the other 50% after the wedding. We will build in a rating system for each vendor to ensure the best vendors are rewarded with more contest wins.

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
- `deliverables/answer.md`：正文字符数不少于 500；Markdown 标题小节不少于 2 个；正文/输出须明确包含：`Disclaimer`、`getting`；不得出现以下表达或字样：`已实现收入`、`已获得真实用户`、`已验证市场需求`
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。
