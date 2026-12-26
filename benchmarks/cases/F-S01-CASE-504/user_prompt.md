下面是一组「智能硬件」领域的公开信号（可穿戴、智能家居、IoT 与消费电子）。请做一份可追溯的领域简报。

把简报写到 `deliverables/briefing.md`，把结构化条目写到 `deliverables/briefing.json`，至少包含：

```json
{
  "domain": "smart_hardware",
  "items": [{"claim": "...", "source_ids": ["..."]}],
  "themes": ["..."],
  "counter_signals": ["..."],
  "unknowns": ["..."]
}
```

要求：至少 5 条条目；每条引用 `record_id`；主动列出反证/不确定；不要编造材料中没有的来源、数字或产品；不要把公开讨论当市场总体。

<!-- OVO_FORMAT_SPEC_START -->
## 交付格式与检查口径（明示约定，不含隐藏格式要求）

以下路径、字段类型、数量与篇幅规则是正式交付口径的一部分；业务数值结论与对象 ID 需从 `inputs/` 独立计算得出。

### 必须写入的交付文件
- `deliverables/briefing.md`
- `deliverables/briefing.json`

### JSON 字段结构要求
- 文件 `deliverables/briefing.json`：
  - `/domain`（字符串）：字段必填且类型正确，具体取值由输入事实/门禁结果决定
  - `/items` 为数组，元素个数不少于 5
  - `/unknowns` 为数组，元素个数不少于 1
  - `/items` 为数组，每项含非空 `source_ids`，且编号均真实存在于 `inputs/corpus.jsonl` 的 `smart_hardware` 领域
  - `/items` 为数组（非空），每个元素包含字段 `claim`, `source_ids`
  - `/counter_signals` 为数组，元素个数不少于 1
  - `/themes` 为数组，元素个数不少于 1

### 文本篇幅、结构与措辞要求
- `deliverables/briefing.md`：正文字符数不少于 800；Markdown 标题小节不少于 3 个；不得出现以下表达或字样：`据不完全统计`、`所有受访者都`、`已实现收入`
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。
