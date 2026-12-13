# Owner Workflow Evaluation

真实任务是产品价值的唯一判据。这个目录放 **公开模板与边界说明**；真实 owner 任务落在 `benchmarks-private/owner-workflow/`，不进入公开仓库、wheel 或导出。

## 一条工作流是什么

一份 `ovo.owner-workflow/1` 记录一个真实任务，同时绑定两臂：

| 字段 | 作用 |
| --- | --- |
| `task.summary` | 忠实摘要；不复制原始 prompt 和私密材料 |
| `task.input_refs` | 输入材料路径与 SHA-256；重放时据此判断材料是否变化 |
| `version_binding` | 产品版本、Git commit、宿主、宿主版本、模型 |
| `arms.host_only` / `arms.host_plus_ovo` | 通用 Agent 基线臂与产品臂；各自记录运行状态、verdict、人工分钟、人工修改、交付物哈希、验收人 |
| `acceptance_budget_minutes` | 低干预上限；只有被接受的产品臂才受它约束 |
| `acceptance` | 具名用户的最终决定；`pending` 不产生 EADR |
| `authorization_ref` | 真实授权引用；`completed` 工作流必填 |

## 命令

```bash
# 1) 从真实输入创建草稿（自动算输入哈希，不复制原文）
python3 -m ovo_eval owner init \
  --workflow-id OW-2026-12-001 --product folovo \
  --title "写一份有来源的行业简报" \
  --summary "从三份公开材料写一份带来源的简报" \
  --input input/facts.md --criterion "结论有来源" \
  --out benchmarks-private/owner-workflow/OW-2026-12-001.json

# 2) 补全版本绑定、两臂运行、人工修改与验收后校验
python3 -m ovo_eval owner validate --root benchmarks-private/owner-workflow --json

# 3) 生成两臂 EADR、人工分钟与重大错误率
python3 -m ovo_eval owner report --root benchmarks-private/owner-workflow --json
```

## 边界

- 没有真实授权输入和具名用户验收时，`eadr` 与 `delta_eadr` 保持 `null`，不按 0% 计。
- 人工修改必须逐条记录路径、分钟数和修改前后哈希；只写“改过”不算记录。
- 报告是描述性统计；同一任务、宿主、模型和版本绑定不匹配时不做配对结论。
- 真实任务资产库的原始会话、凭据、联系人和登录态不进入本目录。
