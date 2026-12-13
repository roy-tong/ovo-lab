# OVO Eval 数据集与用例

`benchmarks/` 有两层资产：

| 目录 | 内容 |
| --- | --- |
| `datasets/` | 公开语料快照、公开价格快照、真实用户请求 |
| `cases/` | 评测用例：任务说明、输入、隐藏参考答案、确定性检查 |
| `registry/` | 能力、场景、套件、用例索引 |
| `rubrics/` | 五款产品的评分维度（含 Vidovo） |

## 数据分层

1. **真实用户请求**（`datasets/real-requests/`）
   - `requests.jsonl`：`user_need` / `user_input` / `expected_result` / `acceptance` / `constraints` / 当时实际交付。
   - `needs.jsonl`：按能力聚合的真实需求。
   - `answers.jsonl`：每条请求的期望结果与参考结果。
   - `CASE-201`：40 个能力用例，直接由这些请求生成。
2. **公开语料**（`datasets/<product>/corpus.jsonl`）
   - Hacker News、GitHub、RSS 的公开讨论与文章；每条带 `record_id`、URL、采集时间和主题。
   - 用于回归、泛化，以及能力用例的可选证据。
3. **公开价格**（`datasets/verovo/`）
   - 公开定价页快照 + 归一化价格表 + 合成账单/用量夹具。

## 公开与私有

- `benchmarks/`：可发布资产（用例、套件、公开语料与公开问答；用例与套件数量以 `python3 -m ovo_eval validate --json` 的 `counts` 为准，不在文档里手写合计）。
- `benchmarks-private/`：私有 cases、请求、suite 与 Rubric 副本；不进入公开仓库、wheel 或导出。数量与结构以 `python3 -m ovo_eval validate --private-root benchmarks-private` 的 `counts` 和错误列表为准，不在文档里手写合计。
- `real-world` 套件当前为空；真实用户请求用例不等于真实业务结果，EADR 仍需要真实授权输入与具名用户验收。
- 校验：`python3 -m ovo_eval validate`（公开）；`python3 -m ovo_eval validate --private-root benchmarks-private`（合计）。校验会检查 `planned_case_count == len(case_ids)`、目录日期不早于版本日期、套件用例已构建。

## 构建顺序

```bash
cd ovo-lab
python3 scripts/collect_eval_corpus.py --product askovo
python3 scripts/collect_eval_corpus.py --product growovo
python3 scripts/collect_eval_corpus.py --product folovo --with-rss
python3 scripts/collect_eval_corpus.py --product verovo
python3 scripts/collect_public_requests.py
python3 scripts/build_eval_dataset.py
python3 scripts/build_real_requests.py   # capability 套件指向 CASE-201
python3 scripts/build_public_qa_cases.py # 精选公开问答，加入 CASE-301
python3 scripts/build_coverage_cases.py  # 补齐 65/65 场景，加入 CASE-401
python3 scripts/build_variant_cases.py   # 四款早期旗舰场景的硬变体，加入 CASE-002..005
python3 scripts/collect_representative_corpus.py  # 行业/语言代表性语料
python3 scripts/collect_domain_corpus.py          # 六领域专项语料
python3 scripts/build_domain_cases.py             # CASE-501..506 领域简报
python3 scripts/build_public_coverage_cases.py   # CASE-601 公开场景补齐
python3 scripts/build_eval_selftests_all.py       # 每个公开用例的 valid/invalid 自检
python3 scripts/audit_dataset_quality.py          # quality.json / QUALITY.md
python3 scripts/split_private_assets.py --apply   # 私有 cases/requests 移到 benchmarks-private
python3 scripts/tag_prompt_families.py   # 声明跨场景 prompt 复用
python3 scripts/audit_dataset_quality.py # 输出 quality.json / QUALITY.md
python3 -m ovo_eval validate
```

`build_eval_dataset.py` 会重建公开语料用例并更新套件；`build_real_requests.py`
会把 capability 套件重置为 40 个真实请求用例。两者顺序不能反。

## 用例编号

- `*-CASE-001`：首批旗舰用例（5 个，含 Vidovo `D-S01-CASE-001`）。
- `*-CASE-101`：公开语料能力用例（补充，不进入 capability 套件）。
- `*-CASE-102`：公开语料泛化用例（12 个）。
- `*-CASE-103`：公开语料回归用例（16 个）。
- `*-CASE-201`：真实用户请求能力用例（45 个，进入 capability 套件）。
- `*-CASE-301`：精选公开问答（12 个，进入 public_qa 套件；开放域补充）。
- `*-CASE-401`：场景补齐用例（28 个 `scenario_coverage` + 13 个 `cross_product`）。
- `*-CASE-501..506`：六个重点领域（互联网/数据/AI/智能硬件/具身智能/泛科技）的公开信号简报。

## 五臂对照

```bash
python3 -m ovo_eval plan --suite flagship --hosts codex \
  --arms host-only,public-prompt,skill-only,product,human-professional \
  --host-model codex=MODEL --out plan.json
```

`--adapters` 配置中的 `adapters.<host>.arm_commands` 可以为每个 Agent 臂提供独立命令。包含 `skill-only` 时四个 Agent 臂均需显式配置。实现 C 臂时只加载 OVO Skill，保留各臂相同的任务、模型、材料、预算、授权与验收口径。人工臂生成同一任务工作区，`NOT_RUN` 表示等待独立专业人工交付，人工臂不计入 EADR。

## 边界

- 公开语料是便利样本，不是代表性市场样本。
- 私有任务只保留资产库的忠实摘要，不复制原始 prompt；公开问答保留原文、署名与许可。
- 真实请求不等于真实业务结果；`delivery_status` 只记录当时状态。
- `real-world` 套件仍为空，需要单独授权的真实用户、外部环境和接受记录。
