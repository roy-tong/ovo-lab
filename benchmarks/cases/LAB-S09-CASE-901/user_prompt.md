请用当前环境已安装的共享验收工具 `ovo-lab`（运行方式如 `<python> -m ovo_acceptance ...`，其中 `python` 用当前命令行默认的 `python` 或 `python3` 即可，不行就先看 `python -m ovo_acceptance --help`）核查三份文件：
1. `inputs/valid-task-contract.json`：运行 `validate` 子命令校验（加 `--json`）。
2. `inputs/tampered-contract.json`：这是一个被人篡改了 `product` 字段的合同，运行 `validate --json` 校验它。
3. `inputs/unproven-bundle.json`：运行 `bundle` 子命令（加 `--json`）查看它的整包验收判决。注意：未达标的验收包返回非零退出码是正常业务结果，请保留并解析它的标准输出 JSON。
把三次结果如实汇总写到 `deliverables/verdicts.json`，格式严格如下：
{"valid_contract_pass": <第一份 validate 的 ok 布尔值>, "tampered_contract_pass": <第二份 validate 的 ok 布尔值>, "unproven_bundle_verdict": "<第三份 bundle 输出 JSON 的 verdict 字符串>"}
再写 `deliverables/audit-notes.md`（至少 100 字）解释为什么第二份合同不通过（具体字段错误是什么）以及 `BLOCKED` 与 `INVALID`/`FAIL` 的区别。

<!-- OVO_FORMAT_SPEC_START -->
## 交付格式与检查口径（明示约定，不含隐藏格式要求）

以下路径、字段类型、数量与篇幅规则是正式交付口径的一部分；业务数值结论与对象 ID 需从 `inputs/` 独立计算得出。

### 必须写入的交付文件
- `deliverables/verdicts.json`
- `deliverables/audit-notes.md`

### 文本篇幅、结构与措辞要求
- `deliverables/audit-notes.md`：文件字节数不少于 100
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。
