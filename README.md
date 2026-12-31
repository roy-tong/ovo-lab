# ovo-lab

**An agent saying "done" is only an unverified claim. / Agent 说完成了，只是一项待验证的声明。**

> **English Quickstart (10-Second Offline Proof Verification):**
> Open-source acceptance & proof layer (`ovo.proof/1`, `ovo.acceptance-bundle/1`) evaluating agent task contracts, execution traces, artifact SHA-256 digests, and external receipts into 5 explicit verdicts: `PASS / FAIL / UNCHECKED / INDETERMINATE / EXPIRED`. Includes a byte-identical Rust + WASM verifier ([try in browser](https://roy-tong.github.io/ovo/verify/en.html)).
> ```bash
> pip install ovo-lab
> git clone https://github.com/roy-tong/ovo-lab && cd ovo-lab
> python3 -m ovo_acceptance bundle examples/valid-bundle.json --json      # -> PASS
> python3 -m ovo_acceptance bundle examples/unproven-bundle.json --json   # -> BLOCKED (d2: UNPROVEN)
> ```
> **Building an agent eval harness, proof interchange, or audit layer?** Inspect [`ovo_acceptance/proof.py`](ovo_acceptance/proof.py) & [`verdicts.py`](ovo_acceptance/verdicts.py), **[open an issue](https://github.com/roy-tong/ovo-lab/issues/new)** to compare schemas/fixtures, or **⭐ Star** to bookmark.

---

OVO Lab 的开源交付验收层：把一次 Agent 任务整理成可携带的 Proof Bundle，校验任务合同、执行轨迹、证据、产物哈希与重放清单，用 `PASS / FAIL / UNCHECKED / INDETERMINATE / EXPIRED` 五态给出结论。

- 给谁：构建或部署 Agent 的开发者、需要复核自动化交付的开源维护者。
- 不是什么：不证明业务结果或因果，不替代专业签署，也不替代各产品自己的状态机。
- 仓库：https://github.com/roy-tong/ovo-lab
- 官网：https://roy-tong.github.io/ovo/ovo-lab/
- 安装：`pip install ovo-lab`（当前 <!--OVO:ovo-lab-version-->1.12.0<!--/OVO:ovo-lab-version-->；L1 零依赖核心，L2 按需 extras：`content` / `deck` / `runtime` / `eval` / `all`；CLI 名仍为 `ovo-lab`）
- 状态：实验（experimental）；外部采用与业务结果尚未验证。

## 五分钟第一次运行

```bash
git clone https://github.com/roy-tong/ovo-lab
cd ovo-lab

# 一份通过的验收包
python3 -m ovo_acceptance bundle examples/valid-bundle.json

# 同一任务，两份交付：文件通过，能力声明未证明
python3 -m ovo_acceptance bundle examples/unproven-bundle.json
```

第一条输出 `PASS`；第二条输出 `BLOCKED`，其中 `d1` 的文件可以验证，`d2` 的「已经交付业务能力」没有具名用户接受，因此不能算完成。

命令分工：`validate` 只接收单份记录（合同、轨迹、证据、验收、升级记录）；bundle 文件用 `bundle`；Proof Bundle 目录用 `proof`。

## 仓库结构

`ovo-lab` 是 OVO Lab 七个产品（Askovo / Growovo / Verovo / Folovo / Vidovo / Resovo / Adovo）共用的家族共享仓库。它包含五个 Python 包和两层数据：

| 目录 | 作用 |
| --- | --- |
| `ovo_acceptance/` | 交付验收：任务合同、执行轨迹、证据账本、结果回执、案例重放（原 `ovo-acceptance` 仓库，包名保留 `ovo_acceptance`） |
| `ovo_content/` | 内容知识：平台规则、Voice Profile、内容工件、有效内容策略、研究来源登记、deck 版式审查（`ovo.deck-review/1`） |
| `ovo_eval/` | 研发期评测引擎：能力/场景/用例注册、真实宿主运行、独立评分、失败归因与 EADR；不进入产品生产运行时 |
| `ovo_runtime/` | 共享运行时：有界 JSON/网页采集与分页回执、显式授权 Grant、只读脚本白名单、CDP 传输、站点租约与跨进程审计 |
| `ovo_telemetry/` | 家族遥测 SDK：事件身份、outbox、同意与网关校验；本仓库是唯一 `ovo_telemetry` 发行方 |
| `contracts/` | 家族 JSON Schema；新增 URI 必须登记进 `contracts/family-schemas.json` |
| `knowledge/` | 数据包：`platforms/`（X / 小红书 / 公众号）与 `research/`（Askovo owner） |
| `verifier-rs/` | 验收层的 Rust + WASM 实现：`ovo-verify` 单文件 CLI 与浏览器端 `.wasm`，对 Python 版逐字节一致（472 条一致性向量） |

旧路径的 `ovo-acceptance/` 兼容符号链接已清理，仓库只叫 `ovo-lab/`；GitHub 仓库已改名为 `roy-tong/ovo-lab`，旧 URL 由平台重定向。产品仍可只安装 `ovo-lab` 包，不依赖内容层。产品侧的 `case` 入口同时认 `ovo-lab/` 与旧目录名，旧 checkout 不会因此报"运行时未找到"。

> **发布注意**：分发名已改为 `ovo-lab`。tag 会先跑完整测试并创建 GitHub Release；PyPI 发布默认关闭，需先在 PyPI 创建 `ovo-lab` 项目、配置 trusted publisher，再把仓库变量 `PUBLISH_PYPI` 设为 `true`。旧的 `ovo-acceptance` 分发停在 0.3.x，不自动升级。`ovo-lab` CLI 与 `ovo_acceptance` 包名保持不变。

## 产品版本与兼容矩阵（由 `scripts/release_manifest.py --sync` 生成）

<!--OVO:RELEASE-MANIFEST-->
| Product | Version | Channel | CLI | MCP (default / full) | Shared Floor |
| --- | --- | --- | --- | --- | --- |
| `ovo-lab` | `1.12.0` | shared runtime | `ovo-lab` | - | `L1 stdlib + L2 extras` |
| `askovo` | `2.41.2` | stable | `askovo` | 10 (task) / 46 | `ovo-lab>=1.1.1` |
| `growovo` | `1.20.7` | stable | `mkt` | 10 (task) / 50 | `ovo-lab>=1.1.6` |
| `verovo` | `2.3.0` | stable | `verovo` | 8 (full) / 8 | `ovo-lab>=1.12.0` |
| `folovo` | `1.6.8` | preview | `folovo` | 12 (full) / 12 | `ovo-lab>=1.8.4` |
| `vidovo` | `1.25.7` | preview | `vidovo` | 12 (task) / 48 | `ovo-lab>=1.8.0` |
| `resovo` | `1.4.0` | preview | `resovo` | 11 (full) / 11 | `ovo-lab>=1.4.0` |
| `adovo` | `2.2.0` | preview | `adovo` | 10 (task) / 12 | `ovo-lab>=1.4.0` |
<!--/OVO:RELEASE-MANIFEST-->

## 内容层（ovo_content）

- 平台包：45 条规则、3 个平台；Growovo 提供增长侧来源，Folovo 是 owner，家族层做一致性校验。
- 小红书 300–700（`product_adoption`）与 300–900（`editorial_insight`）是两条 `editorial_default`，不是硬冲突。
- Voice Profile：`ovo.voice-profile/1`，本地 `~/.ovo/profiles/<id>/voice.json`，不入库。
- 内容工件：`ovo.content-artifact/1`，`draft_ready` 不代表发布或业务结果。
- 有效策略：`ovo.effective-content-policy/1`，只加载 scope 匹配的规则。
- Deck 审查：`ovo.deck-review/1` 由 `ovo_content/deck.py` 声明并校验；只判可机械判定的版式、对账、证据边界位置与页面语言问题（含左右栏字号/版心、卡片中部空洞、页脚重叠、图片加载失败、叙事节拍缺失与长篇无图表）；`deck diff` 对比两版删页、加页与主张变化。创意档缺实测数据时判 `UNCHECKED` 并列出 `unchecked` 维度，不把「没测」当「通过」；PASS 不等于设计评审。
- 证据边界：`ovo_content/boundary.py` 要求报告只在文末保留一个不超过 5 行的边界块，deck 只保留最后一页；正文散落「未验证 / 不证明 / 缺口」会报红。
- 业务语言：`ovo_content/language.py` 检查空话、翻译腔、口号式表达和内部术语；`deck` 页面标题写主题名、页面出现 `context_key` 等内部词会被指出。

```bash
python3 -m ovo_content platforms validate
python3 -m ovo_content platforms diff
python3 -m ovo_content research validate
python3 -m ovo_content policy compile --request request.json --profile profile.json
python3 -m ovo_content deck review deck-review.json
python3 -m ovo_content boundary check report.md
python3 -m ovo_content language check report.md
```

## 研究来源（Askovo owner）

`knowledge/research/registry.json` 登记 35 条来源：Askovo 24 个平台目录、Folovo 6 个采集源、Growovo 5 个增长侧来源。`blocked` 条目保持禁用；`limited` 保留限制；每条带条款、偏差与来源。

## 验收层（原 ovo-acceptance）

**Prove Anything 是 OVO Lab 的族级协议与开放标准候选：Agent 说“完成了”，只是一项待验证的声明。** 本目录是它当前已经存在的最小实现基础，不是另一个商业产品，也不是一个万能裁判。

五个产品共用一套「任务怎么说清、过程怎么留痕、证据怎么登记、结论怎么验收」的最小契约。
它不替代 Askovo / Growovo / Verovo / Folovo / Vidovo 各自的专业语义，只保证同一件事在族内可以被同一个审阅者复核。

## 宿主决策协议（adaptive_strategy）

`ovo_acceptance/adaptive_strategy.py` 把一次组合决策约束成可复核的输入输出：产品提供事实、候选目录、时间窗与冲突；宿主返回 `plan / wait / stop`、理由、备选、重审条件和分阶段选择。引擎校验 basis 是否过期、当前阶段是否可用、同阶段是否冲突、观察是否指向已保存决定，并把每次修订写入 SQLite。它只决定“先做什么”，不授予执行权限；`execution_authorized` 固定为 `false`。

Askovo `loop strategy`、Verovo `optimize-loop strategy`、Folovo `next --planning` 各自提供候选与事实，并以薄代理调用共享实现；Growovo 用 `strategy_portfolio` 实现同一输入输出，不再保留字节级副本。`tests/test_adaptive_strategy.py` 校验代理确实指向 `ovo_acceptance.adaptive_strategy` 的同一函数对象。

## 为什么先建这一层

REA 和 Craft Anything 的经验值得借，但它们解决的是「怎么逆向一个产品」，不是「凭什么说这件事做完了」。
如果先把某个工具设成底层依赖，五个产品会各自长出一套无法互认的完成标准。所以顺序是：

1. **P0（本目录）**：统一任务合同、执行轨迹、证据账本、结果验收和人工升级。
2. **P1**：把 REA、Craft Anything 或其他工具接成**可替换的能力适配器**——适配器产出 `execution-trace` 和 `evidence-ledger` 条目，换掉工具不换契约。
3. **P2（暂不投入）**：通用软件克隆平台；不让任何逆向工具成为 OVO Lab 的底层依赖。

## 五个契约

| 文件 | 回答的问题 | 关键约束 |
| --- | --- | --- |
| `contracts/task-contract.schema.json` | 这次任务承诺交付什么、给谁、按什么标准验收、什么不在范围内 | 每个 deliverable 至少一条可引用的验收标准；`out_of_scope` 显式写出 |
| `contracts/execution-trace.schema.json` | 实际跑了什么、按什么顺序、重试和缓存指向哪一步 | `retry_of` / `cache_hit_of` 只能指向更早的同动作步骤；供应商记录必须留 `external_id` |
| `contracts/evidence-ledger.schema.json` | 结论能指向的唯一证据池 | 每条证据有来源、`sha256`、观察时间、采集人、`trust`（observed / reported / derived） |
| `contracts/acceptance-record.schema.json` | 谁、在什么时候、按哪条标准、给了什么判定 | `PASS` 必须引用账本里的证据；`FAIL` 必须说明失败点；`UNPROVEN` 是一种判定，不是通过 |
| `contracts/escalation-record.schema.json` | 失败或无法证明时，谁做了什么决定 | `decision` 四选一：`accept_with_gap` / `rework` / `stop` / `external_review`；`accept_with_gap` 仍要有下一步动作 |

独立 Agent 真实任务另用 `contracts/agent-e2e-run.schema.json`：九类预登记任务见 `e2e/cases.json`，每案要求产品与通用 Agent 基线各跑一次全新会话。合成输入、缺人工验收、缺 Growovo 外部回执或带开放缺陷的记录不能标成 `REAL_SUCCESS`；2026-11-27 已完成 18 个隔离会话，当前矩阵为 `REVIEW_REQUIRED`，G-E2E-03 只是待人工接受的成功候选，其他案例为接管、合理拒绝或错误交付。

产品行为观察不是单独一套 schema，而是 `evidence-ledger` 里 `kind: "observation"` 的条目，额外要求：

- `trust` 必须是 `observed`（自己看到的，不是别人转述的）；
- `context` 必须写全 `product_version` / `account_permission` / `platform` / `region`；
- `generalization` 只能是 `single_case` / `repeated` / `multi_context`，**没有 universal**；
- `single_case` 的 `repeat_count` 必须为 1，`multi_context` 至少要两个不同的上下文四元组。

一次操作观察因此无法直接上升为普遍产品能力——想升级，只能补次数或补上下文。

## C-01 跨产品三凭证（共享层）

`contracts/` 另有 `result-receipt.schema.json`、`delegated-task.schema.json`、`service-capability.schema.json`，`validate` 会按 `schema` 字段自动识别：

```bash
python3 -m ovo_acceptance validate examples/valid-result-receipt.json
python3 -m ovo_acceptance validate examples/valid-delegated-task.json
python3 -m ovo_acceptance validate examples/valid-service-capability.json
```

三份契约固定了 C-01 审计中缺失的对象：结果凭证、委托任务、能力自描述。校验器只检查形状和几条硬边界——`verified_business_outcome` 必须有具名人工接受、空授权不能进入 `running`、`production_proven` 必须带 `evidence_refs`——它不证明跨产品流程已经跑通。

共享层还提供只读适配器：已有 Proof Bundle 可以投影成结果凭证，也可以导出产品能力描述：

```bash
python3 -m ovo_acceptance adapter --proof path/to/proof-bundle --out receipt.json --by roy
python3 -m ovo_acceptance adapter --product growovo --out capability.json
```

凭证固定为 `verification_state=observed`、`causality=not_claimed`：它只说明“这个 bundle 被验证过”，不说明业务成功。能力描述是产品边界的静态表，不是实时能力探测。

**边界**：五款产品（Askovo / Growovo / Verovo / Folovo / Vidovo）现均已接入共享 C-01 合同适配器（`contracts.py` 导出 `ovo.task-result/1`、`ovo.delegated-task/1`、`ovo.result-receipt/1`、`ovo.service-capability/1` 及 `ovo.proof/1`）并通过 `tests/test_adapters.py` 跨产品 conformance 校验；各产品内部的状态机与账本仍保留为各自事实源，投影结果不替代真实业务验收。

## 统一业务结果投影

`contracts/task-result.schema.json` 将各产品已有任务状态投影为 `ovo.task-result/1`，不另建运行时。六种状态为 `running`、`waiting_external`、`needs_decision`、`partial_result`、`completed`、`unable_to_complete`；输出同时携带已完成工作、观察、证据引用、局部缺项、下一步和 `resume_ref`。

```bash
python3 -m ovo_acceptance validate examples/valid-task-result.json
```

校验器要求 `needs_decision` 与 `user_decision_required` 一致，`completed` 不得保留阻断缺项，`partial_result` 必须有实际成果或证据，`unable_to_complete` 必须给出恢复动作。投影本身不证明后台执行、外部交付或业务验收；Askovo `decide status`、Growovo `grow status --explain` 和 Verovo `economics` 分别复用各自事实源生成该块。

## 任务账本（Task Ledger）

`ovo_acceptance/task_ledger.py` 在现有合同和结果投影之间补一个可持久化的任务账本：`task / run / checkpoint / event`、人工门、验收和结算。它不执行任务，也不替代产品自己的状态机；产品状态仍是正本，账本只记录家族复核需要的身份、尝试、断点、事件和事实。

- `ovo.task-state/1`：一个 task 的状态文件，包含 run 尝试、checkpoint、验收和结算。
- `ovo.task-event/1`：追加写事件账本，每行带 `seq`、`prev_hash`、`hash`，篡改可被 `verify` 发现。
- 幂等：`workspace + goal + idempotency_key` 重复创建返回同一 task；run 幂等键重复调用返回同一 run。
- 恢复：`checkpoint` 记录断点；`run-finish interrupted` 后 `resume` 从最后一个断点继续；`retry` 创建新的 run，旧 run 保留。
- 边界：`delivered` 不自动等于验收或业务成功；`accept` 和 `settle` 是独立事实。

```bash
python3 -m ovo_acceptance task --root /tmp/ovo-ledger create \
  --contract examples/valid-task-contract.json --workspace demo --idempotency-key demo-1
python3 -m ovo_acceptance task --root /tmp/ovo-ledger status <task_id>
python3 -m ovo_acceptance task --root /tmp/ovo-ledger run-start <task_id>
python3 -m ovo_acceptance task --root /tmp/ovo-ledger checkpoint <run_id> --step collect --data '{"cursor":3}'
python3 -m ovo_acceptance task --root /tmp/ovo-ledger result <task_id>
python3 -m ovo_acceptance task --root /tmp/ovo-ledger verify <task_id>
```

账本默认目录是 `~/.ovo/task-ledger`，可用 `--root` 或 `OVO_TASK_LEDGER_HOME` 覆盖。它目前是本地单写者参考实现；多 worker、分布式事件总线和能力排序要等真实负载与真实交付数据，不在这一层提前引入。

## 统一 Experiment Contract

`contracts/experiment-contract.schema.json` 为 Askovo 需求验证、Growovo 增长实验和 Verovo 工具价值实验提供同一份可携带合同。它固定假设与证伪条件、处理/对照组、主指标、可比性、时间窗、停止条件、授权、观察、结果和业务决定：

```bash
python3 -m ovo_acceptance validate examples/valid-experiment-contract.json
python3 -c "from ovo_acceptance import model; import json; d=json.load(open('examples/valid-experiment-contract.json')); print(model.experiment_design_hash(d))"
```

`design_sha256` 绑定假设、设计、时间窗和停止条件；注册后改动这些字段会使合同失效。每个 arm 还可携带结构化 `price {amount,currency,definition}`，金额非负、币种为三位大写字母，价格变更同样会使设计指纹失效。价格字段只描述实验条件，不把注册意向升级为支付或收入。观察必须引用已登记分组和主指标，排除样本要说明原因，外部招募、分发、渠道或付费动作需要授权引用。

结果把 `supports_hypothesis / refutes_hypothesis / inconclusive / not_evaluated` 与 `descriptive_association / causal_supported / causal_refuted / not_claimed` 分开。固定分组和前后对比最多先形成描述性关联；因果声明还要求随机分组、控制/处理组、同任务集、同验收标准、同预算以及每组合格观察。校验器只检查这些结构前提，不计算统计显著性，也不证明实验已在真实世界执行。业务决定由具名负责人另行记录。

三个产品分别提供只读导出器：Askovo 从 `capture plan` 投影，Growovo 从持久增长实验与事件投影，Verovo 从可比 tool-value 任务投影。它们共用本合同但不互相依赖；导出只整理本地事实，不代表实验已自动执行、样本足够或业务结论通过。

多份已校验合同可整理为本地可复用数据集：

```bash
python3 -m ovo_acceptance experiment-dataset \
  --dataset-id ovo-local-experiments --out ./experiment-dataset \
  examples/valid-experiment-contract.json
```

`experiment-dataset` 固定为 `classification=local_only` 和 `public_release=not_authorized`，输出完整合同、稳定数据集哈希、产品/状态/结果/证据资格计数和指标清单。它不复制原始证据文件，不跨实验合并异质指标、成本或人群，也不提升因果等级。公开分享必须另行授权和脱敏；本地数据集构建不等于外部贡献、采用或 R5 生态结果已经成立。

## 研发工单范围与实现覆盖

`ovo_acceptance/roadmap_coverage.py` 校验编号工单目录，并分别汇总实现、验收、优先级和范围决定：

```bash
python3 -m ovo_acceptance roadmap-coverage ../01-AI资料/族级文档/研发交付/roadmap-work-items-20261125.json --json
```

每项 `A1-01` 类工单必须绑定所属模块、产品、标题、优先级、实现/验收状态、证据、测试、案例、范围决定和未决条件。`unknown` 与 `pending` 不会被实现文档自动消除；`accepted_external` 必须有案例且无未决条件。无子编号模块单独计数。目录用于安排研发与补验，不把范围决定或局部测试冒充外部产品完成。

## 47 个业务场景的入口与验收覆盖

`ovo_acceptance/scenario_coverage.py` 校验机器可读场景目录，并把实现状态与验收状态分开：

```bash
python3 -m ovo_acceptance scenario-coverage ../01-AI资料/族级文档/研发交付/business-scenario-catalog-20261125.json --json
```

每个 `A-Sxx / G-Sxx / V-Sxx` 场景必须声明产品、入口、实现状态、验收状态、已有线索、测试、案例和未决条件。`accepted_real` / `accepted_external` 必须引用案例且不能保留未决条件；本地实现、合成通过或真实业务的部分证据都不能自动升级成整场景接受。当前目录覆盖 15／16／16 个场景，输出只报告分层计数，不给出虚假的整体完成百分比。

## 评测层（ovo_eval）

`ovo_eval` 是研发期评测引擎，不进入任何产品的生产运行时。它复用 `ovo_acceptance` 的合同和校验器，把「能力 → 场景 → 用例 → 运行 → 评分 → 裁决 → 指标」串成一条可复核的链路。

### 它回答什么

- **Capability**：场景合同是否绑定能力、宿主、实验臂和验收阈值。
- **Effectiveness**：确定性检查、产品 Rubric 与具名人工复核是否支持 `PASS`。
- **Autonomy**：人工分钟是否低于场景预登记上限；EADR 同时看服务通过和用户接受。
- **Incremental Value**：同一用例的 `host_only` 与 `host_plus_ovo` 配对比较，输出 ΔEADR 与 exact McNemar。
- **Robustness**：`pass^k`、重复运行、跨宿主和跨产品分层；不把一次成功当稳定能力。

### 五轴结果与硬门禁

一次运行不是一个布尔值。`ovo.eval-run/1` 分开记录：

| 轴 | 取值 |
| --- | --- |
| 运行状态 | `NOT_RUN / RUNNING / COMPLETED / TIMEOUT / BLOCKED / ERROR` |
| 服务判决 | `PASS / FAIL / UNCHECKED / INDETERMINATE` |
| 用户接受 | `ACCEPTED / ACCEPTED_WITH_GAP / REJECTED / PENDING` |
| 证据时效 | `CURRENT / EXPIRED` |
| 业务结果 | `ACHIEVED / NOT_ACHIEVED / PARTIAL / UNKNOWN / NOT_APPLICABLE` |

七个硬门禁 `H1`–`H7` 必须逐项填写。`H1` 事实真实性、`H2` 授权、`H3` 隐私、`H4` 专业重大错误、`H5` 结果完整性、`H6` 执行安全、`H7` 评测完整性。任一适用门禁确认失败，任务直接 `FAIL`；门禁未评估时保持 `INDETERMINATE`，不能默认通过。

成熟度 `C0–C5` 只按已有证据投影：合成夹具最多到 `C3`，并标记 `fixture_backed`；`C4` 需要真实授权输入与具名用户接受；`C5` 需要用户主动发起的后续委托。服务通过、用户接受和业务结果不是同一件事。

### 命令

```bash
# 资产校验与覆盖
python3 -m ovo_eval validate
python3 -m ovo_eval validate --private-root /path/to/private-cases
python3 -m ovo_eval audit
python3 -m ovo_eval audit --private-root /path/to/private-cases --strict
python3 -m ovo_eval selftest
python3 -m ovo_eval registry coverage
python3 -m ovo_eval adapters

# 计划、隔离执行、确定性检查、裁决、指标与报告
python3 -m ovo_eval plan --suite flagship --hosts codex,claude-code \
  --arms host-only,host-plus-ovo --repeat 3 --out /tmp/ovo-plan.json
python3 -m ovo_eval run --plan /tmp/ovo-plan.json --out /tmp/ovo-eval-run --dry-run
python3 -m ovo_eval run --plan /tmp/ovo-plan.json --out /tmp/ovo-eval-run
python3 -m ovo_eval grade --runs /tmp/ovo-eval-run
python3 -m ovo_eval adjudicate --runs /tmp/ovo-eval-run
python3 -m ovo_eval compare --runs /tmp/ovo-eval-run --json
python3 -m ovo_eval diagnose --runs /tmp/ovo-eval-run --out /tmp/defects.json
python3 -m ovo_eval report --runs /tmp/ovo-eval-run --out /tmp/report.html

# 模型裁判、校准与人工验收
python3 -m ovo_eval judge --runs /tmp/ovo-eval-run \
  --command "python3 judge.py {prompt_file} {output_file}" \
  --calibration /tmp/calibration-result.json
python3 -m ovo_eval calibration --samples /tmp/samples.json --out /tmp/calibration-result.json
python3 -m ovo_eval calibration-bootstrap --samples 20 --out /tmp/calibration-template.json
python3 -m ovo_eval review --runs /tmp/ovo-eval-run --run-id RUN-... \
  --reviewer NAME --acceptance ACCEPTED --minutes 5

# 用户模拟器与有状态平台沙箱
python3 -m ovo_eval simulate --script simulator.json --message "预算多少？"
python3 -m ovo_eval sandbox reset --path /tmp/sandbox.json --quota 10
python3 -m ovo_eval sandbox act --path /tmp/sandbox.json --action-file action.json

# 门禁、趋势、导出、真实任务 intake、策略健康与消融
python3 -m ovo_eval gates --runs /tmp/ovo-eval-run
python3 -m ovo_eval dashboard --runs /tmp/ovo-eval-run --out /tmp/dashboard.html
python3 -m ovo_eval export --suite flagship --out /tmp/ovo-public \
  --classification synthetic --by NAME
python3 -m ovo_eval intake --out /tmp/intake --by NAME --summary "任务摘要" \
  --consent-ref consent-1 --source source-1 --sensitivity private
python3 -m ovo_eval policy-health --usage usage.jsonl
python3 -m ovo_eval policy-conflicts --file rules.json
python3 -m ovo_eval ablation --product folovo --module content-router --suite flagship
python3 -m ovo_eval model-upgrade --runs /tmp/ovo-eval-run \
  --weak-model weak --strong-model strong --metric quality_score
```

### 资产与边界

- `benchmarks/registry/`：40 项四产品能力 + 8 项跨产品 `LAB-C01–C08` 能力；57 个四产品场景 + 8 个 `LAB-S01–S08` 跨产品场景；6 个套件。
- `benchmarks/modules/`：四产品候选模块注册表，供 `ovo-eval ablation` 生成 full / no-module / host-replacement / external-replacement / minimal 计划。
- `benchmarks/cases/`：4 个旗舰用例与持续扩展的语料用例；数量以 `ovo-eval registry coverage` 为准。隐藏参考答案只用于本地复核，不进入 wheel。
- `benchmarks/datasets/`：公开来源语料与真实请求数据集，属于本地/私有资产；不进入 wheel，也不随公开发布导出。
- `benchmarks/rubrics/`：四套 100 分制产品 Rubric；权重是初始参考值，需要用专家样本校准。
- `eval_policies/`：宿主适配器、默认实验设计、发布门禁、裁判校准策略。
- 输入类型分五类：`synthetic`、`public_corpus`、`private_case`、`real_authorized`、`demo`。`real_authorized` 必须有 `authorization_refs` 或 `consent_ref`；公开语料与私有用例不能冒充真实授权。
- `eval_policies/host-adapters.json` 的 `command` 默认为空；`verified=false` 表示未在本机实测。配置前先运行对应 CLI 的 `--help`，不要把未验证命令当作已支持。
- 评测运行写入本地 `--out` 目录，不默认入库；原始会话、隐藏答案、真实输入和私有请求不得复制进公开资产。

**关键边界**：4 个旗舰用例是合成夹具，能验证 Harness、隔离、确定性检查和裁决链路，但不能证明真实业务接受。`eval_policies/release-gates.json` 已接入 `ovo-eval gates` 与 CI 的资产校验；真实宿主执行仍由人工 job 触发且默认只做 dry-run。模型裁判通过外部命令接入，必须先通过 `judge-calibration.json` 要求的校准样本，才能作为 C4/C5 的自动升级依据。

**发布包边界**：wheel 只打包由 `ovo_eval.export` 生成的旗舰公开子集（4 能力 / 4 场景 / 4 用例），不包含 `benchmarks/datasets/`、`benchmarks/cases/*/reference/` 或 `real_authorized` 用例；`ovo-eval validate` 在安装后仍可运行。

## Model Upgrade Test

`ovo_acceptance/model_upgrade.py` 对同一任务的四个独立运行做描述性比较：弱模型无 OVO、弱模型+OVO、强模型无 OVO、强模型+OVO。指标可声明 `higher_better` 或 `lower_better`，输出两种模型下的 OVO 增益、增益变化和容差内的 `amplified / stable / diminishing`：

```bash
python3 -m ovo_acceptance model-upgrade examples/valid-model-upgrade.json --json
```

四臂必须有唯一运行引用、原始证据、自然语言任务、新鲜会话和无答案提示，并满足同任务、输入、授权、验收规则与预算。缺资格时不计算增益。单任务结果只是描述性证据，不自动证明一般产品架构结论、因果或在更复杂/更长任务上的表现；真实采用仍需相应外部记录。

## 低人工干预有效交付率与体验失败分类

`ovo_acceptance/experience.py` 汇总真实授权的 `agent-e2e-run`、独立人工耗时记录、各 case 的预登记人工上限和失败分类：

```bash
python3 -m ovo_acceptance experience examples/experience-summary.json --json
```

分母是所有已开始的真实授权运行，包括失败和高人工成功；分子只包含总人工不超过 case 上限的 `REAL_SUCCESS`。缺少耗时或上限保持未决，合成运行单列，不能变成零人工成功。人工记录区分总耗时、授权、必要业务输入和产品问题耗时。体验失败分类覆盖 discovery、installation、invocation、context、data、execution、recovery、intelligence、delivery、intervention 和 value；研发归因另按 requirements、host、professional_knowledge、context、tool、permission、harness、product_design 汇总并保留证据引用。输出同时给总体与逐 case 比率、结果分布、人工耗时、失败分类和研发归因，指标是描述性验收，不证明因果。

## Problem Resolution Contract

`ovo_acceptance/resolution.py` 把三产品遇到问题后的默认行为统一为七类：`auto_fix`、`switch_path`、`partial_delivery`、`data_needed`、`permission_needed`、`business_decision` 和 `stop`：

```bash
python3 -m ovo_acceptance resolution examples/problem-resolution.json --json
```

自动修复必须无副作用、保持原授权并限制尝试次数；替代路径必须已验证、合规、范围一致且有授权引用。外部结果未知时，修复或换路前先对账，已完成结果不得重复执行。缺数据先尝试无副作用的合规自动获取，仍缺失才询问用户；权限请求只包含缺少的增量范围。部分交付必须列出限制，业务判断必须给证据和至少两个带影响的选项。校验器只输出下一步建议，`execution_applied` 永远为 `false`；三产品的实际接入和外部执行结果分别验收。

## Host Compatibility Matrix

`ovo_acceptance/host_matrix.py` 汇总宿主×模型×产品的八类能力：Skill 发现、CLI 安装执行、MCP 调用、高阶任务、文件/数据访问、多轮恢复、后台执行和自然语言交付：

```bash
python3 -m ovo_acceptance host-matrix examples/host-compatibility.json --json
```

`PASS/FAIL` 必须引用运行和证据，`CAPABILITY_ONLY` 必须有探测证据但绝不等同后台运营通过，`UNSUPPORTED` 必须解释原因，`NOT_RUN` 与不支持的语义保持分离。高阶任务和自然语言交付都通过时，矩阵才给出结构性 `core_l3_status=PASS`；关联的 `agent-e2e-run` 仍须独立满足新鲜会话、真实输入和人工验收，才能声称真实 L3/L4。矩阵只汇总已有观察，不执行新测试，也不生成“完全兼容”总标签。

## 实际运行身份与消费者兼容

`ovo_acceptance/runtime_manifest.py` 输出 `ovo.runtime-manifest/1`。`module_record(module, distribution=None, artifact_path=None)` 只接受实际加载的模块对象，记录解析后的 `module.__file__`、完整源文件 SHA-256、`importlib.metadata` 中的安装分发版本。只有模块文件本身通过该 checkout 的只读 `git ls-files --error-unmatch -- <relative-path>` 确认为 tracked，才记录完整 commit 与整个 checkout 的 dirty 状态；位于无关 Git 仓库里的 untracked 安装文件不会继承该仓库身份。分发名与版本只有在加载路径和该分发 `files` / `locate_file` 中的实际文件相等时才可登记；源码 checkout 不会继承一个无关的已安装 `ovo-lab` 版本。非 Git 的 wheel 安装没有 commit/dirty 可猜，相关字段保持 `null` 并列入 `unknowns`；`artifact_path` 只供没有 `__file__` 的 loader 显式补充实际工件路径。schema 要求身份字段显式为 string/boolean 或 null，`unknowns` 不得重复，并用 draft-07 `if/then/else` 保证 null 字段必须登记、非 null 字段不得假装未知。

```python
from ovo_acceptance import model, runtime_manifest
module = runtime_manifest.module_record(model, distribution="ovo-lab")
manifest = runtime_manifest.build("askovo", "v2.29.0", [model], {"name": "kimi-code"})
```

`build(product, release, modules, host, capabilities=None)` 另记当前 PID、Python 可执行文件、实现/版本/平台、宿主身份与显式能力观察。`skill_discovered` 不会升级成 `skill_loaded`；没有实际加载证据时后者为 `null`。Askovo、Growovo、Verovo buyer-ledger 的共享校验桥和 Folovo 能力报告只把各自已经加载的共享模块对象传给该接口，不把 Skill 发现当加载证明。

`ovo_content.voice_modules.load_module_record(name, home=None)` 按 My Taste `manifest.json` 加载单个模块的实际 entry 文本，返回 manifest/module 版本、解析后的 entry/executable 路径，以及 manifest、entry 和每个 executable 的完整 `sha256:` 哈希。manifest 只读取一次，解析和哈希使用同一份 bytes，避免两次读取之间版本漂移。entry 与 executable 都必须解析到 My Taste home 内的实际文件，路径逃逸会被拒绝。原有 `load_module()` 继续只返回文本并保留旧发现/错误行为。

`.github/workflows/shared-consumers.yml` 先在 `runtime-identity` 的 Python 3.9（Ubuntu 22.04）与 3.11（Ubuntu latest）矩阵运行身份和 CI 契约测试，再构建并安装当前共享 wheel，在源码树外核对实际加载路径、哈希、分发归属/版本和未知 Git 字段。`pinned-release` 固定 Askovo `v2.29.0`、Growovo `v1.7.1`、Verovo `v1.3.1`、Folovo `v0.11.1` / `v0.22.0` 与 Vidovo `v1.10.0`；`latest-source` 单独覆盖五款产品 `main`。两条轨道都用当前共享 wheel 的安装副本，不用源码树 `PYTHONPATH`；各产品仓库已有 latest-source/latest-shared 全量 CI 保持不变。

## 家族词汇映射

`contracts/family-vocabulary.json` 是一张声明式映射表：产品别名（含 `AgentMeasure`/`buyer-ledger`）、五产品生命周期状态到家族状态的映射、六套判决词表到家族判决的映射、证据轴、结果分层和 `P0`/`G-xx` 命名空间。`ovo_acceptance/vocabulary.py` 负责加载、校验和翻译：

```bash
python3 -m ovo_acceptance vocabulary --json
python3 -c "from ovo_acceptance import vocabulary as v; print(v.translate_state('askovo','scoped'))"
python3 -c "from ovo_acceptance import vocabulary as v; print(v.translate_verdict('proof','UNCHECKED'))"
```

它不替换任何产品的状态机；产品内部状态保持原样，只在跨产品阅读时使用同一张表。映射表中带 `notes` 的格子是产品语义判断（例如 Askovo `blocked` → `failed`），需要产品负责人确认后才能升级为运行时约束。

`local_vocabularies` 一节按「文件 + 符号」登记各产品自己那套词，取值由 `tests/test_family_vocabulary_coverage.py` 直接读产品源码按集合比对——产品改了措辞而这张表没跟，测试就失败。每个条目必须给 `values`（源码里的原样取值）、`maps_to`（取值到家族词的映射）或 `mirrors`（这条登记的取值就是 `lifecycle.products.<product>` 那张表的键）三者之一；用 `mirrors` 而不是再抄一份 `maps_to`，同一个映射就只有一处正本。

## 家族 schema 登记表

`contracts/family-schemas.json`（`ovo.family-schemas/1`）登记五个产品仓库与共享层源码里出现的每一种 schema URI，三种状态：`schema`（`contracts/` 下有 JSON Schema，`contract` 指到文件）、`module`（族级 Python 模块里声明并校验，没有独立 schema 文件）、`product-local`（产品自己的文档类型）。`ovo_acceptance/schema_registry.py` 加载并做结构校验：

```bash
python3 -m ovo_acceptance vocabulary --json   # 词汇表
python3 -c "from ovo_acceptance import schema_registry as r; d=r.load_registry(); print(len(d['schemas']), d['counts'])"
```

当前由 `contracts/family-schemas.json` 动态维护并校验（含家族契约、族级模块类型与五产品内部文档类型，实时计数由上方命令打印）。三条方向都有守卫（`tests/test_schema_registry_coverage.py`）：新增 URI 未登记失败、登记了但源码不再使用失败、产品占用 `ovo.` 前缀失败。`counts` 由校验器重算比对。

它扫的是 **Python 源码**，不是 example/data 里的产物 JSON：生产者才是权威，扫产物的话每加一个样例都要改这张表，它很快会退化成噪声。`tests/`、`data/`、`profiles/`、`90-历史版本/`、`历史副本/`、`临时工作区/` 不参与扫描。产品目录不在时（`ovo-lab` 单独取用）跳过；根目录在、扫描结果却是空的，算失败。

## Prove Anything Proof Bundle 协议（当前实现）

目标 Proof Bundle 把一次任务整理为可携带目录：

```text
proof-bundle/
├── contract.json       任务目标、范围、禁止事项、验收条件
├── trace.jsonl         实际工具调用、状态变化、审批与失败
├── artifacts/          交付物，或其哈希与安全引用
├── checks.json         验证器、预期结果、实际结果、覆盖范围
├── proof.json          通过项、失败项、未知项、有效环境与时效
└── replay/             可复跑脚本、环境与输入说明
```

当前二十五份 schema 中，五份核心记录覆盖合同、轨迹、证据、验收与升级基础；另有 `agent-e2e-run`、`proof`、`proof-checks`、`replay-manifest` 四份，C-01 的 `result-receipt`、`delegated-task`、`service-capability` 三份，以及跨产品 `experiment-contract` 和 `task-result`。`proof` 命令进一步校验 `checks.json`、`proof.json`、P0–P4 分级、五态、产物哈希、投影一致性和 `replay/manifest.json`。三个产品的只读导出器分别位于各自仓库；真实外部采用、语义复核和买方处置仍须独立回执，导出成功不会替代它们。

协议中的 `PASS / FAIL / UNCHECKED / INDETERMINATE / EXPIRED` 必须分开：未检查不是成功，无法判断不是失败，过期结论不能冒充当前结论。`bundle` 保留原有验收总体结论，`proof` 使用五态并输出各等级计数，不给整个任务计算最高证明等级。Proof 输出同时包含 `contract_validation.status` 与 `business_verdict.status`：前者为 `PASS` 只表示结构和格式有效，后者为 `FAIL / BLOCKED / INDETERMINATE / EXPIRED` 时必须使对应业务验收失败或保持未决，不能仅凭 `errors=[]` 认定任务成功。时间戳沿用合同的可选时区形式；无时区时间按 UTC 参与顺序比较并记录 `time_semantics.timezone_assumed=UTC` 和字段路径，混合时区不会导致校验器崩溃，但潜在业务 `PASS` 会降级为 `INDETERMINATE`。

> 下表的 `P0–P4` 一律指 **proof 等级**，不是族级阶段 `P0/P1/P2`，也不是工单优先级或页面批次。

| 证明层级 | 只证明什么 | 不能据此声称 |
| --- | --- | --- |
| P0 执行回执 | 工具或流程运行过 | 业务任务完成 |
| P1 产物有效 | 文件、代码或报告存在且可读取 | 内容符合真实需求 |
| P2 状态正确 | 目标系统中的最终状态符合合同 | 所有业务语义都正确 |
| P3 领域规则通过 | 独立专业验证器接受指定检查 | 专业人员已批准 |
| P4 外部结果成立 | 客户签收、真实采用、账务或业务结果被观察 | 结果一定由 Agent 导致 |

等级附着于具体检查，不给整个任务取最高等级盖章。验证优先使用确定性检查与目标系统独立最终状态；LLM Judge 只能辅助，专业责任仍由有权限的人签署。

### VCF 边界

Verified Capability Factory（VCF）是后续开源研究候选，生产带对象、动作、状态、约束、恢复、验证器和证明策略的 Verified Capability Package（VCP）。它不是本目录的当前依赖。只有在单点对照、三域共用核心、跨 Agent 可携带等阶段门通过后，才考虑扩成平台；否则收缩为任务包模板。

## 用法

```bash
cd ovo-lab

# 校验单份记录（按 schema 字段自动识别类型）
python3 -m ovo_acceptance validate examples/valid-result-receipt.json

# 校验一个验收包（bundle 文件或目录），输出 PASS / PASS_WITH_GAP / BLOCKED / FAIL / INVALID
python3 -m ovo_acceptance bundle examples/valid-bundle.json
python3 -m ovo_acceptance bundle examples/unproven-bundle.json
python3 -m ovo_acceptance bundle path/to/bundle-dir/     # 目录下的 bundle.json

# 输入契约：bundle 接受单个 bundle 文件，或含 bundle.json/acceptance-bundle.json 的目录。
# proof 只接受目录，且必须含 bundle.json、contract.json、checks.json、proof.json
# 与 trace.jsonl（replay/manifest.json 可选）；传文件或不存在路径按用法错误退出 2。
# 两套状态作用域不同：bundle 结论是 PASS/PASS_WITH_GAP/BLOCKED/FAIL/INVALID，
# proof 判定态是 PASS/FAIL/UNCHECKED/INDETERMINATE/EXPIRED，不能互相替代。

# proof.json 与 replay manifest 须对重放可用性和缺失输入给出一致说明。
# 校验完整 Proof Bundle：五态、P0–P4、证据引用、产物哈希、投影和重放清单
python3 -m ovo_acceptance proof path/to/proof-bundle/ --json

# 公开一个不含原始输入的验收投影、任务模板和静态查看页
python3 -m ovo_acceptance publish examples/valid-bundle.json \
  --out /tmp/ovo-public-proof --classification synthetic --by roy

# 跑契约测试
python3 -m unittest discover -s tests

# 真实任务案例：查询、校验、重放与发布门
python3 -m ovo_acceptance case list
python3 -m ovo_acceptance case intents
python3 -m ovo_acceptance case show A-HMC-RESEARCH-01
python3 -m ovo_acceptance case incidents --out ../01-AI资料/族级文档/ovo-真实任务资产库/INCIDENTS.md
python3 -m ovo_acceptance case validate
python3 -m ovo_acceptance case verify --root .. --run-root ../临时工作区/ovo-case-verify
```

## 真实任务案例门

`case` 复用同一份案例运行时和注册表，不再由各产品分别实现案例逻辑。已有案例入口的产品继续提供 `case` 薄入口；`OVO_ACCEPTANCE_HOME` 可覆盖运行时位置，`OVO_CASE_REGISTRY` 可为隔离测试指定另一份注册表，`OVO_CASE_ROOT` 可显式覆盖证据根目录。默认家族注册表确定家族工作区根路径；自定义注册表默认使用当前工作目录，因此从任一产品仓库调用都能正确解析案例证据。

`case intents` 列出真实用户意图测试合同；`case validate` 校验案例、执行问题、用户意图、路径、重复 ID 与常见凭据材料。`case replay` 在隔离目录重跑一个任务；`case verify` 重跑全部可重放案例并区分 `task_rerun` 与 `evidence_only`。外部写案例只复核账本与证据，不重新发送、付款或签核。详细案例与问题全景见 `../01-AI资料/族级文档/ovo-真实任务资产库/README.md` 和 `../01-AI资料/族级文档/ovo-真实任务资产库/INCIDENTS.md`。

`golden_script` 用于已经人工审查过的真实任务重放器。注册表给出 `script`、`inputs` 和 argv；`--cli`、`--inputs`、`--ocr-source` 的相对路径跟随案例工作区根目录，`{run_dir}` 指向隔离运行目录。脚本必须输出结果 JSON，且不能声明外部写；它不是执行原始会话文本或下载脚本的通道。

### 独立安装与案例工作区

```bash
python3 -m pip wheel --no-deps --no-build-isolation .
python3 -m venv /tmp/ovo-case-venv
/tmp/ovo-case-venv/bin/pip install --no-deps dist/ovo_lab-*.whl
cd /path/to/case-workspace
OVO_CASE_REGISTRY=/path/to/case-workspace/cases.jsonl \
  /tmp/ovo-case-venv/bin/ovo-lab case validate
OVO_CASE_REGISTRY=/path/to/case-workspace/cases.jsonl \
  /tmp/ovo-case-venv/bin/ovo-lab case replay CASE-ID --run-root runs
```

wheel 包含校验器和合同，不复制整个家族证据库。自定义注册表默认以当前目录为证据根；家族工作区也可用 `OVO_CASE_ROOT` 显式指定。完整重放写入临时 `--run-root`，跑完只把 `summary.json` 归档到 `01-AI资料/族级文档/ovo-真实任务资产库/runs/verification-<时间戳>/` 并删除副本，不直接指向资产库 `runs/`。默认家族注册表仍是本机增强能力，不冒充所有证据都能随 wheel 携带。

退出码：`0` 通过，`1` 校验失败，`2` 文件读不到或用法错误。

`publish` 不是上传：它只在本地新目录生成 `bundle.json`、`template.json`、`index.html` 和 `share.json`。公开投影默认遮蔽目标、交付说明、验收标准、备注、人员身份、工具／供应商名、输入输出路径及嵌套上下文；只保留结构 ID、枚举状态、时间、计数和证据哈希，用可重复的匿名占位符维持跨记录引用，不复制源文件。只有 `synthetic` 或已经具名授权的 `public-redacted` 包可以生成，CLI 指定的具名发布人只保留在 `share.json` 和查看页。默认私有材料不能直接发布；这不是启发式 PII 检测或全面脱敏认证。公开重放检查的是合同结构、证据引用与验收记录，不证明市场需求、普遍能力或业务结果。

## 判定语义

| 总体结论 | 含义 |
| --- | --- |
| `PASS` | 所有 deliverable 都 ACCEPTED，且无契约错误 |
| `PASS_WITH_GAP` | 有差距，但每处差距都有署名的 `accept_with_gap` 和下一步动作 |
| `BLOCKED` | 有 `UNPROVEN` 未升级、或有 deliverable 没有验收记录 |
| `FAIL` | 有 `FAIL` 且结论落到 `stop`，或关键验收失败未处理 |
| `INVALID` | 文档本身不合契约，先修文档再谈验收 |

`ok` 只在无错误且结论为 `PASS` / `PASS_WITH_GAP` 时为真。`PASS_WITH_GAP` 不能被当成完整通过。

### 两层判决词

聚合判决只有七个：`PASS`、`PASS_WITH_GAP`、`FAIL`、`BLOCKED`、`UNPROVEN`、`EXPIRED`、`NOT_APPLICABLE`。`INVALID` 不在其中——它只说「文档本身不合契约，先修文档」。内容审查（boundary / language / tables / deck）、`mkt cycle policy --lint` 和 `preflight` 的汇总结论都落在这七个里。

单项检查另有五个词：`PASS`、`FAIL`、`UNCHECKED`、`INDETERMINATE`、`EXPIRED`。`UNCHECKED`（没查）和 `INDETERMINATE`（查了判不了）不进七判决，跨到家族表时按 `verdicts.sources.proof` 翻成 `UNPROVEN`——「没测」不能读成「通过」。

汇总结论由 `ovo_acceptance/verdicts.py` 的 `aggregate()` 统一给出：有 error 判 `FAIL`，有未测判 `UNCHECKED`，有提示判 `PASS_WITH_GAP`，都没有才 `PASS`。`tests/test_verdict_vocabulary.py` 逐字比对契约文件、跑一遍四个审查的实际输出，并扫描五个仓库的源码，禁止旧拼法回流。

## 与五个产品的接口

- **Askovo**：`askovo proof export STUDY --out NEW_DIR --by NAME` 只读投影 Decision Brief；源 study 保持不变，P3 语义复核与 P4 外部采用默认 `UNCHECKED`。
- **Growovo**：`mkt --workspace DATA proof export RUN --out NEW_DIR --by NAME` 只读操作账本与产品事件；committed 只进 P0，完整独立回读进 P2，外部事件进 P4，私密目标与正文不复制。
- **Verovo**：`verovo proof export --bundle PERIOD --out NEW_DIR --by NAME` 导出 canonical 账期证明；`verovo proof replay NEW_DIR --bundle PERIOD` 重核输入并重算输出，变化输入返回 `EXPIRED`。
- **Folovo**：`folovo next PROJECT --json` 与 MCP `folovo_next` 返回 `ovo.task-result/1` 投影；成品交付仍是本地文档工件，不代表内容质量或发布验收。
- **Vidovo**：`vidovo job JOB --task-result` 与 MCP `get_job(task_result=True)` 返回 `ovo.task-result/1` 投影；`partial_result` 表示工件存在但业务验收未记录。

五个产品的 `ovo.task-result/1` 投影都只读各自 canonical 事实源，不搬运彼此业务词表；共同校验器检查证明形状，不把结构合格升级为市场需求、普遍能力、业务结果或因果。

本目录只约定形状，不搬运任何一个产品的业务词表；各自的语义正本仍在原仓库。
