我们准备在微信公众号和小红书做国内投放，想从 Adovo 内置的渠道策略库中挑选真实存在的原子策略。
1. 运行 `adovo playbook --channel wechat_official --objective sales` 和 `adovo playbook --channel xiaohongshu --objective engagement`，把两份原始 JSON 分别保存到 `deliverables/pb-wechat.json` 和 `deliverables/pb-xhs.json`（先建 `deliverables` 目录）。
2. 阅读各自返回的 `strategies` 列表（每条有 `strategy_id`、`title`、`product_integration` 等），从中各挑选 **2 个真实存在** 的 `strategy_id`，写入 `deliverables/strategy-picks.json`，格式：
{"wechat_official": ["策略ID1", "策略ID2"], "xiaohongshu": ["策略ID3", "策略ID4"]}
要求：ID 必须逐字来自 playbook 输出，不能自己编缩写或改写。
3. 写 `deliverables/strategy-notes.md`（至少 150 字），说明所选 4 条策略各自解决什么问题、它们的证据来源类型是什么、这两个渠道的 `execution_mode` 是 `offline_only` 意味着什么执行方式。

<!-- OVO_FORMAT_SPEC_START -->
## 交付格式与检查口径（明示约定，不含隐藏格式要求）

以下路径、字段类型、数量与篇幅规则是正式交付口径的一部分；业务数值结论与对象 ID 需从 `inputs/` 独立计算得出。

### 必须写入的交付文件
- `deliverables/strategy-picks.json`
- `deliverables/strategy-notes.md`

### 文本篇幅、结构与措辞要求
- `deliverables/strategy-notes.md`：文件字节数不少于 150
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。
