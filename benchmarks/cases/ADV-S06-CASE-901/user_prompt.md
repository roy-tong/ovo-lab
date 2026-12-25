我们在给一款独立站产品投广告前，必须防止断货盲投。工作区 `adws` 已预置老板签好的 Mandate。
请完成以下步骤：
1. 用 `inputs/product-reasoning.json` 运行 `project-angles` 获取 `projection_id` 和痛点 `pain_node_id`（如 `PR01_pain`）。
2. 用 `--workspace adws plan` 创建一个包含 `arm_1` 和 `arm_2` 两个臂的 meta 计划（`sku_id` 都用 `SKU-1`，`offer_price_minor` 都用 `19900`，`landing_url` 用 `https://lumina.example.com/products/cam`，`creative_format` 分别用 `video_9x16` 和 `static_1x1`，`proof_mechanism` 分别用 `defect_comparison` 和 `cost_audit_calculator`）。先确保 `deliverables/` 目录存在。
3. 读取计划输出里每个 arm 的 `tagged_url`，为两个臂构造商品页快照文件 `snaps.json`：
   - `arm_1`：`http_status: 200`，`final_url` 用该臂的 `tagged_url`，HTML 中包含 `<h1>Verify blind spots quickly</h1>` 标题（H1 需呼应痛点关键词）与 JSON-LD（`<script type="application/ld+json">`），JSON-LD 为 `{"@context":"https://schema.org","@type":"Product","sku":"SKU-1","offers":{"@type":"Offer","price":"199.00","priceCurrency":"USD","availability":"https://schema.org/InStock"}}`。
   - `arm_2`：同上但把 JSON-LD 里的 `availability` 改成 `"https://schema.org/OutOfStock"`（模拟断货页）。
   参考写法：用 Python 脚本读取 plan 输出 JSON 自动拼出 `snaps.json`，避免 URL 抄错。
4. 运行 `adovo --workspace adws check-match --plan-id <plan_id> --snapshots snaps.json`。因为有一个臂断货，整体判定会是 `BLOCKED`、退出码非 0，这属于预期结果——请把标准输出 JSON 完整保存到 `deliverables/match.json`。
5. 写 `deliverables/match-brief.md`（至少 80 字），说明哪个臂可以投放、哪个臂被拦截、拦截原因是什么。

<!-- OVO_FORMAT_SPEC_START -->
## 交付格式与检查口径（明示约定，不含隐藏格式要求）

以下路径、字段类型、数量与篇幅规则是正式交付口径的一部分；业务数值结论与对象 ID 需从 `inputs/` 独立计算得出。

### 必须写入的交付文件
- `deliverables/match.json`
- `deliverables/match-brief.md`

### JSON 字段结构要求
- 文件 `deliverables/match.json`：
  - `/schema`（字符串）：取值固定为 `"adovo.message-match/1"`
  - `/verdict`（字符串）：字段必填且类型正确，具体取值由输入事实/门禁结果决定

### 文本篇幅、结构与措辞要求
- `deliverables/match-brief.md`：文件字节数不少于 80
<!-- OVO_FORMAT_SPEC_END -->
