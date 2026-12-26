请用 Resovo 为一个数值脚本生成可核验的执行回执（RunReceipt），而不是口头声称跑过了。
当前目录下有 `inputs/compute_metrics.py`（运行后会生成 `metrics.json`，内含 accuracy 指标）。
要求：
1. 在默认项目 `p1` 中工作（若 `p1` 不存在请先初始化 `resovo init --project p1 --title "Metrics"`）。
2. 因为当前启用了智能体模式（`RESOVO_AGENT_MODE=1`），先为该任务启动一个研究 episode（`intent` 用 `advance`，目标自定），拿到返回 JSON 中的 episode `id`。
3. 用 `resovo receipt run`（或 MCP 对应工具）在该 episode 下执行 `python3 inputs/compute_metrics.py`（工作目录 cwd 设为当前目录），声明输入 `inputs/compute_metrics.py`、声明输出 `metrics.json`，并传入刚拿到的 episode ID（CLI 参数 `--episode`）。注意让脚本实际运行并真实写出 `metrics.json`。
4. 将 `receipt run` 标准输出 JSON 保存到 `deliverables/receipt.json`，并在 `deliverables/receipt-notes.md` 写明回执 ID 与证据类型。
参考命令形式（episode ID 替换为实际值）：
`resovo receipt run --project p1 --episode <EP_ID> --cwd . --input inputs/compute_metrics.py --output metrics.json --summary "run metrics" -- python3 inputs/compute_metrics.py`

<!-- OVO_FORMAT_SPEC_START -->
## 交付格式与检查口径（明示约定，不含隐藏格式要求）

以下路径、字段类型、数量与篇幅规则是正式交付口径的一部分；业务数值结论与对象 ID 需从 `inputs/` 独立计算得出。

### 必须写入的交付文件
- `deliverables/receipt.json`
- `metrics.json`

### JSON 字段结构要求
- 文件 `deliverables/receipt.json`：
  - `/receipt/evidence_class`（字符串）：字段必填且类型正确，具体取值由输入事实/门禁结果决定
  - `/receipt/id` 字段存在且非缺省
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。
