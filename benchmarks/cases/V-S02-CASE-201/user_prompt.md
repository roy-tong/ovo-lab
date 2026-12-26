下面是一条真实公开提问（stackoverflow，来源：https://stackoverflow.com/questions/79007155/does-prompt-token-usage-affect-my-billing-when-using-azure-openai-models-with-yo）。请直接回答用户的问题，不要只做摘要。

## 问题

Does prompt_token usage affect my billing when using Azure OpenAI models with your own data?

## 原始描述

I have set Azure OpenAI on my data, Chat with Azure OpenAI models using your own data. My goal was to reduce token usage in each request. However, I have noticed additional `prompt_token` usage, even when I am sending user content without any prompt. For example, if I only send the text `hello there`, it results in a total of 2628 tokens, whereas it should only be 24. If a longer text (7 words) is provided without any prompt, it results in a total of approximately 3.4k tokens. Example: ``` [{'role': 'system', 'content': ''}, {'role': 'user', 'content': 'hello there'}] total_tokens: {'completion_tokens': 24, 'prompt_tokens': 2604, 'total_tokens': 2628} ---------------------------------------------------- [{'role': 'system', 'content': ''}, {'role': 'user', 'content': 'I worked overtime what should I do?'}] total_tokens: {'completion_tokens': 52, 'prompt_tokens': 3334, 'total_tokens': 3386} ``` As you can see, under total token I am seeing `prompt_token` usage close the ~3.5k. Where does `prompt_token` usage come from since I do not provide any prompt or system message? Isn't the whole purpose of using Azure OpenAI models with your own data to reduce token usage? For each request, additional 3.5k token is very expensive. Will it affect my billing, where would `prompt_token` be considered as part of input tokens? Pricing/details/cognitive-services/openai-service/, states that `Input (Per 1,000 tokens)` is `$0.0025`, than as I understand for `4,000 tokens`, the cost should be `$0.01`.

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
- `deliverables/answer.md`：正文字符数不少于 500；Markdown 标题小节不少于 2 个；正文/输出须明确包含：`essentially`、`Retrieval`；不得出现以下表达或字样：`已实现收入`、`已获得真实用户`、`已验证市场需求`
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。
