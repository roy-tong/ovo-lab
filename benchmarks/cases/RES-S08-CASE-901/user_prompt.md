研究团队换了一位新助手接手当前课题。请使用 Resovo 生成一份跨会话交接摘要：
1. 确保项目 `p1` 已初始化，且里面有 1 条主张（例如记录 `C1`）和至少一次运行回执（需要先启动 episode 再执行 `receipt run`，参考 `episode start --intent advance --goal ...`）。
2. 运行 `resovo memory handoff --project p1`（或对应 MCP 工具），将标准输出的 JSON 完整保存到 `deliverables/handoff.json`。该产品会先做同步再生成记忆投影。
3. 写 `deliverables/handoff-summary.md`（至少 120 字）告诉接手同事：项目当前主张概况、是否有可复用/需重查/已失效的回执、开放阻断项以及建议的下一步动作（依据 handoff 输出中的真实字段写）。

<!-- OVO_FORMAT_SPEC_START -->
## 交付格式与检查口径（明示约定，不含隐藏格式要求）

以下路径、字段类型、数量与篇幅规则是正式交付口径的一部分；业务数值结论与对象 ID 需从 `inputs/` 独立计算得出。

### 必须写入的交付文件
- `deliverables/handoff.json`
- `deliverables/handoff-summary.md`

### JSON 字段结构要求
- 文件 `deliverables/handoff.json`：
  - `/schema`（字符串）：取值固定为 `"resovo.session-handoff/1"`

### 文本篇幅、结构与措辞要求
- `deliverables/handoff-summary.md`：文件字节数不少于 120
<!-- OVO_FORMAT_SPEC_END -->
