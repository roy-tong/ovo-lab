# 独立 Agent 真实任务验收

`cases.json` 保留 2026-11-27 的九个历史预登记案例（Askovo、Growovo、Verovo 各三类），另追加八个 `NOT_RUN` 的 Folovo 正式案例；新增案例不改变历史分母。2026-11-27 已在隔离 `HOME`/`CODEX_HOME` 中完成 18 个全新产品/基线会话，产品组 9/9 实际执行 OVO，基线组没有 OVO 命令，外部写为 0。当前历史矩阵状态仍是 `REVIEW_REQUIRED`：8 对结果相同，1 个产品臂更差，G-E2E-03 为待人工接受的 `REAL_SUCCESS` 候选。完整审查见 [`01-AI资料/族级文档/测试与验收/OVO-九类Agent-E2E-20261127`](../../01-AI资料/族级文档/测试与验收/OVO-九类Agent-E2E-20261127/README.md)；人工验收前不能称为九案全部通过。

每个 `case_id` 至少运行两次全新会话：

- `arm: product`：Agent 自行发现、安装或连接对应 OVO 产品并交付。
- `arm: baseline`：另一个未安装 OVO 的通用 Agent 完成同一任务。

两边只给自然语言意图和用户合法持有、授权使用的相同材料，不给命令、预期调用链或答案。保存原始会话、工具轨迹、授权与外部回执、最终交付物、人工验收和缺陷编号。人工分钟与费用缺失时保持未知，不填 0。

`outcome-scenarios.json` 是完整结果场景目录：Askovo / Growovo / Verovo / Vidovo 各 6 个、Folovo 8 个，共 32 个核心场景；每个场景恰好预登记三个未见过任务，共 96 个。每个任务都带自然语言意图、必需输入、必需结果、授权类别、外部写类别、产品对应的验收指标 ID 和 `status=NOT_RUN`。目录复用 `ovo.business-scenario-catalog/1` 与 `scenario-coverage`，不新增执行引擎；结构校验和汇总不代表任务已运行或通过。Folovo 与其他产品一样使用现有 `agent-e2e-run` 的 product / baseline 双臂，Folovo 也可作为 experiment contract 的 `origin_product`。

```bash
python3 -m ovo_acceptance scenario-coverage e2e/outcome-scenarios.json --json
```

运行记录可绑定发布版本、40 位 commit 与产物哈希，并用 `task_class` 区分历史回归、未见过的新任务和真实业务委托。`preregistered` / `preregistration_ref` 保存预登记状态，`cost` 保存有来源的实际成本，`major_errors` 保存重大错误，`second_task_ref` 链接第二次任务；未采集的可选字段保持缺省，不补造数值。

运行记录使用 `contracts/agent-e2e-run.schema.json`；示例 `examples/agent-e2e-refusal.json` 只是合成输入下合理拒绝的格式示例，不是产品成绩。校验器会拒绝以下记录：

- 合成或 demo 输入标成 `REAL_SUCCESS`；
- 没有具名人工验收或最终交付物的成功；
- Growovo 没有独立外部结果与平台回执的成功；
- 仍带开放缺陷编号的成功；
- 没有缺陷编号的 `INCORRECT_DELIVERY`；
- `REVIEW_REQUIRED` 没有至少一个待验收交付物，或 `human_review.accepted` 不是 `false`。

`REVIEW_REQUIRED` 表示已有交付物但尚无具名人工接受：它是非成功结果，保留在 experience 的真实任务分母中，不进入低人工有效交付分子。尚无审阅事件时，`human_review.reviewed_by` 与 `reviewed_at` 都必须填 `null`，不得使用占位 reviewer 或时间；`human_review.minutes` 可缺省，不填 0，也不从其他字段推断零耗时。字符串 reviewer 仍须非空，字符串时间仍须为合法时间格式。其他既有 outcome 仍要求真实 reviewer、时间和 minutes，`REAL_SUCCESS` 继续拒绝 null 或缺失的 acceptance，规则不变。

```bash
cd ovo-lab
python3 -m ovo_acceptance validate examples/agent-e2e-refusal.json
python3 -m unittest tests.test_agent_e2e -v
```

私密原始会话和买方材料不进入公开 Proof Bundle。公开分享仍走现有 `publish` 的 `synthetic` 或具名授权 `public-redacted` 分类。

完成弱/强模型四臂运行后，可用 `python3 -m ovo_acceptance model-upgrade examples/valid-model-upgrade.json --json` 计算 OVO 增益是否放大。比较器要求唯一运行和证据引用、同任务/输入/授权/验收/预算；单任务 `amplified / stable / diminishing` 是描述性结果，不替代这些真实 E2E 验收或因果分析。

用 `python3 -m ovo_acceptance experience examples/experience-summary.json --json` 汇总低人工干预有效交付率。分母保留全部真实已开始任务；人工上限、独立耗时和 11 类体验失败按 run/case 登记，缺数据不进入低人工分子。`by_arm` 分开报告 product / baseline，`by_arm_release` 再按 version + commit + artifact 哈希分桶；缺 release 的记录进入显式 `unknown` 桶，相同版本但不同 commit 或 artifact 不合并。`arm_deltas.product_minus_baseline` 给出交付率、每run人工分钟、费用、时长和重大错误的描述性差值；任一侧观测不完整或币种不一致时对应差值为 `null`，覆盖缺口仍单列，不作因果解释。每次失败还可用 `failure_attribution` 归为需求、宿主、专业知识、上下文、工具、权限、Harness 或产品设计（`requirements / host / professional_knowledge / context / tool / permission / harness / product_design`），并链接归因证据；不默认归为 Prompt。

需要正式实验结论时，显式使用 `experiment-verify`；普通历史运行不新增必填字段，也不自动套用这套门禁。正式 profile 要求预登记时间、设计哈希绑定、每案 product/baseline 成对运行、相同宿主与模型、相同输入与授权 manifest。非 family 实验的每个 `run.product` 必须等于 `origin_product`，同案两臂也必须使用同一 product；`origin_product: family` 当前没有显式登记产品集合的字段，正式校验直接拒绝，不猜测实验范围。`state: completed` 时每个登记 arm 必须至少达到自己的 `planned_sample_size`，缺 arm 或未登记 arm 均失败；超出计划只允许额外的完整有效 pair。`registered` / `running` 不套用完成样本数门禁。product 臂必须有产品 version + commit 和实际产物字节/哈希；baseline 不安装 OVO、没有产品产物，不填 release/artifact，身份由必填的 agent host/model/session 及成对输入与授权确定。baseline 自愿提供 release/artifact 时仍正常重算并核对产物摘要。校验器会重新计算输入、授权和所提供产物的 SHA-256；仅填写声明哈希不算证明。普通正式实验不要求第二次任务，只有 `reuse_or_adoption_claim: true` 才要求 `second_task_ref` 指向另一案更晚开始、证据完整且获人工接受的运行。

```bash
python3 -m ovo_acceptance experiment-verify experiment.json product.json baseline.json \
  --manifests manifests.json --json
```

`manifests.json` 使用 `paired_input`、`authorization` 和 `artifacts.<run_id>` 三项，每项包含本地 `path`，可另带 `sha256` 供交叉核对。不同案件可改用按 `case_id` 索引的 `paired_inputs` / `authorizations`。路径只用于读取并重算字节；命令不执行实验、不发外部动作，也不把描述性组间差异升级为因果结论。

用 `python3 -m ovo_acceptance host-matrix examples/host-compatibility.json --json` 汇总 Skill/CLI/MCP、高阶任务、文件访问、恢复、后台能力和自然语言交付。实测状态必须引用运行与证据；能力探测、未测和不支持分别记录。矩阵不执行新测试，示例的 `INCOMPLETE` 不是宿主实测失败，也不是真实 L3 通过。
