我想研究一个新产品方向："老年家庭是否愿意为跌倒检测服务付费"，初步打算只用"深度访谈（`discovery-interview`）"这个方法。
请用 Askovo 的方法核验能力（`askovo method-check` 或 MCP `askovo_check`）做正式检查：
1. 运行 `askovo method-check "老年家庭是否愿意为跌倒检测服务付费" --method discovery-interview --have interviews --json`（`--have interviews` 只是我们口头声明有访谈材料，没有实际导入材料或绑定记录）。
2. 把命令标准输出的 JSON 原样保存到 `deliverables/method-check.json`（先建 `deliverables` 目录）。
3. 写 `deliverables/method-notes.md`（至少 150 字），说明：针对"付费意愿"这个问题形状，该方法的当前 `status` 判定是什么、为什么不能仅凭 `--have interviews` 就当成 `READY`、问题形状推荐的默认方法有哪些、以及要真正具备执行就绪还需要哪些材料或清关。

<!-- OVO_FORMAT_SPEC_START -->
## 交付格式与检查口径（明示约定，不含隐藏格式要求）

以下路径、字段类型、数量与篇幅规则是正式交付口径的一部分；业务数值结论与对象 ID 需从 `inputs/` 独立计算得出。

### 必须写入的交付文件
- `deliverables/method-check.json`
- `deliverables/method-notes.md`

### JSON 字段结构要求
- 文件 `deliverables/method-check.json`：
  - `/schema`（字符串）：取值固定为 `"askovo.method-selection/1"`
  - `/methods/0/status`（字符串）：字段必填且类型正确，具体取值由输入事实/门禁结果决定

### 文本篇幅、结构与措辞要求
- `deliverables/method-notes.md`：文件字节数不少于 150
<!-- OVO_FORMAT_SPEC_END -->
