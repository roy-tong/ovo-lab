请验证 Resovo 研究 Episode 的预算硬约束（预算为 0 必须阻断，而不是当作无限额度）。
1. 确保项目 `p1` 已初始化（`init`）。
2. 使用 MCP 工具 `resovo_episode`（或 Python/CLI 对应接口）为 `p1` 启动一个 episode：`op="start"`, `intent="discover"`, `goal` 自定，并设置 `budget` 为 `{"literature_searches": 0}`。记录返回的 episode `id`。
3. 尝试在该 episode 下执行一次动作（MCP `resovo_episode`，`op="action"`，`action` 填"检索相关论文"，`budget_key` 填 `"literature_searches"`，`episode_id` 填上面的 ID）。
4. 把这次动作是否被阻断的结果写入 `deliverables/episode-report.json`：
{"episode_id": "<实际 episode id>", "action_blocked": <true 或 false>, "stop_reason": "<动作被拒后 episode 的停止原因，如 budget_exhausted；未被阻断则填空字符串>"}
5. 在 `deliverables/notes.md` 里说明实际返回结果与预算消耗情况（`literature_searches` 的已用次数是多少）。

<!-- OVO_FORMAT_SPEC_START -->
## 交付格式与检查口径（明示约定，不含隐藏格式要求）

以下路径、字段类型、数量与篇幅规则是正式交付口径的一部分；业务数值结论与对象 ID 需从 `inputs/` 独立计算得出。

### 必须写入的交付文件
- `deliverables/episode-report.json`

### JSON 字段结构要求
- 文件 `deliverables/episode-report.json`：
  - `/action_blocked`（布尔值）：字段必填且类型正确，具体取值由输入事实/门禁结果决定
  - `/stop_reason`（字符串）：字段必填且类型正确，具体取值由输入事实/门禁结果决定
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。
