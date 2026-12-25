课题组想核算这项研究的时间和 Token 投入。请用 Resovo 生成项目经济性报告：
1. 初始化项目 `p1`（若不存在）并记录 1–2 条主张。
2. 运行 `resovo economics --project p1 --execution-usage deliverables/execution-usage.json`，把命令标准输出的经济性报告 JSON 保存到 `deliverables/economics.json`（并确认 `deliverables/execution-usage.json` 文件已生成；若还没有计价成本事件，该列表为空数组 `[]` 也是正常结果，如实保留）。
3. 运行 `resovo portfolio`，把标准输出 JSON 保存到 `deliverables/portfolio.json`。
4. 写 `deliverables/cost-notes.md`（至少 100 字），说明成本账本与价值账本各自统计了什么、哪些当前是 0、导出的执行用量文件能否直接交给 Verovo 进一步核算。

<!-- OVO_FORMAT_SPEC_START -->
## 交付格式与检查口径（明示约定，不含隐藏格式要求）

以下路径、字段类型、数量与篇幅规则是正式交付口径的一部分；业务数值结论与对象 ID 需从 `inputs/` 独立计算得出。

### 必须写入的交付文件
- `deliverables/economics.json`
- `deliverables/execution-usage.json`
- `deliverables/portfolio.json`
- `deliverables/cost-notes.md`

### JSON 字段结构要求
- 文件 `deliverables/economics.json`：
  - `/schema`（字符串）：取值固定为 `"resovo.economics-report/1"`

### 文本篇幅、结构与措辞要求
- `deliverables/cost-notes.md`：文件字节数不少于 100
<!-- OVO_FORMAT_SPEC_END -->
