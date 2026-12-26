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

<!-- OVO_FORMAT_SPEC_START -->
## 交付格式与检查口径（明示约定，不含隐藏格式要求）

以下路径、字段类型、数量与篇幅规则是正式交付口径的一部分；业务数值结论与对象 ID 需从 `inputs/` 独立计算得出。

### 必须写入的交付文件
- `deliverables/article.md`
- `deliverables/outline.json`
- `deliverables/slides.pptx`

### JSON 字段结构要求
- 文件 `deliverables/outline.json`：
  - `/sections` 为数组，元素个数不少于 4
  - `/evidence_ids` 为数组，元素个数不少于 3
  - `/platform`（字符串）：字段必填且类型正确，具体取值由输入事实/门禁结果决定

### 文本篇幅、结构与措辞要求
- `deliverables/article.md`：正文字符数不少于 1800；Markdown 标题小节不少于 4 个；正文/输出须明确包含：`观点`、`E1`、`E2`、`E3`；不得出现以下表达或字样：`赋能`、`颠覆式创新`、`据不完全统计`；外部 URL 仅限以这些前缀开头：`https://example.org/`

### 证据编号与文件包核验
- `deliverables/slides.pptx` 压缩包须包含条目：`[Content_Types].xml`、`ppt/presentation.xml`。
- `deliverables/slides.pptx` 的 PPTX 幻灯片页数不少于 6 页（必须为真实可打开的 pptx 包）。
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。

### 引用与 URL 写法

正文引用证据时只写语料中的 `record_id`（例如 `hn:...` 或 `github:...`），不要写任何 `http://` 或 `https://` URL，也不要附加 URL 链接。
