# 真实用户请求数据集

这个数据集回答三个问题：

1. **用户真实需求是什么？** `user_need`
2. **用户真实输入/会问什么？** `user_input`
3. **用户想要的答案和结果是什么？** `expected_result`、`acceptance`、`reference_answer`

## 数据组成

| 类型 | 来源 | 输入形态 | 结果形态 |
| --- | --- | --- | --- |
| `private_case` | 真实任务资产库的交付案例 | 忠实任务摘要（不复制原始私有 prompt） | 交付物、执行方式、业务结果、采用情况、验收标准 |
| `private_intent` | 真实任务资产库的用户意图 | 忠实任务摘要 | 用户验收标准与约束 |
| `stackoverflow` | Stack Overflow 官方 API | 公开问题原文 | 被接受/最高票答案原文（CC BY-SA 4.0） |
| `ask_hn` | Hacker News 官方 API | Ask HN 问题原文 | 高赞顶层回答原文 |

公开记录：153 条；按产品 askovo=39, folovo=37, growovo=43, verovo=34；按来源 ask_hn=132, stackoverflow=21。私有记录 42 条在 `benchmarks-private/datasets/real-requests/requests-private.jsonl`。

## 使用边界

- 私有任务只保留资产库已经 curated 的摘要，不复制原始 prompt、联系人、Cookie 或登录态。
- 公开问答保留作者署名和许可；社区答案不是唯一正确解，评分需要 Rubric 和人工复核。
- 真实请求不等于真实业务结果；`delivery_status` 只记录当时状态。
- 构建器生成的 `CASE-201` 真实请求能力用例（当前 25 个）；能力套件还保留产品旗舰与 Vidovo 工程用例，构建器不会覆盖它们。`CASE-301` 是精选公开问答用例；公开语料回归/泛化用例仍保留在 `benchmarks/cases/`。

## 重建

```bash
cd ovo-lab
python3 scripts/collect_public_requests.py
python3 scripts/build_real_requests.py
python3 -m ovo_eval validate
```
