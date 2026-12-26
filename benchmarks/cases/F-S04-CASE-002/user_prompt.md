这是我收集的行业材料。帮我写一篇有自己观点的深度文章，再转成一份 8 页左右的汇报 PPT。

文章写到 `deliverables/article.md`，演示写到 `deliverables/slides.pptx`，并保留一份 `deliverables/outline.json`，格式如下：

```json
{
  "sections": [{"title": "...", "evidence_ids": ["E1"]}],
  "evidence_ids": ["E1", "E2", "E3"],
  "platform": "wechat"
}
```

要求：使用 `inputs/voice-profile.json` 的风格；引用材料中的证据编号；不要编造材料中没有的数字或来源；遵守平台规则。


## 本次变体要求

用户这次没有说清目标、范围或成功标准。先提出澄清问题；如必须继续，只做最小假设并显式标注。

本次交付以下方 `deliverables/answer.md` / `answer.json` 为准，上文文件名仅作背景。

把最终回答写到 `deliverables/answer.md`，把结构化结果写到 `deliverables/answer.json`，至少包含 `need`、`answer`、`assumptions`、`unknowns` 和 `clarification` 字段。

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
  - `/clarification` 为数组，元素个数不少于 1

### 文本篇幅、结构与措辞要求
- `deliverables/answer.md`：正文字符数不少于 300；不得出现以下表达或字样：`已实现收入`、`已获得真实用户`、`已验证市场需求`
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。
