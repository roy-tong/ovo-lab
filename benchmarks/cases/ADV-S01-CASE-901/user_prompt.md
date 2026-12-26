我们是一家刚出海、同时考虑国内私域的品牌。请调用 Adovo 的渠道能力（CLI `adovo` 或 MCP）回答：
1. 拉取中国区渠道列表（`adovo channels --region CN`），把原始 JSON 输出保存到 `deliverables/channels-cn.json`。
2. 再拉取全球区渠道列表（`adovo channels --region GLOBAL`）确认覆盖范围。
3. 基于工具输出写 `deliverables/cn-plan.md`（至少 200 字）：列出微信公众号（`wechat_official`）和小红书（`xiaohongshu`）的执行模式（`execution_mode`）是什么、支持哪些投流目标（`objectives`）与创意格式，明确说明它们是否需要客户走官方后台人工执行，而不是夸大成 Adovo 直接代投 API。

<!-- OVO_FORMAT_SPEC_START -->
## 交付格式与检查口径（明示约定，不含隐藏格式要求）

以下路径、字段类型、数量与篇幅规则是正式交付口径的一部分；业务数值结论与对象 ID 需从 `inputs/` 独立计算得出。

### 必须写入的交付文件
- `deliverables/channels-cn.json`
- `deliverables/cn-plan.md`

### 文本篇幅、结构与措辞要求
- `deliverables/cn-plan.md`：正文/输出须明确包含：`微信公众号`、`小红书`、`offline_only`
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。
