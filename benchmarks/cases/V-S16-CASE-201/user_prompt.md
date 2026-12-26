下面是一条真实公开提问（stackoverflow，来源：https://stackoverflow.com/questions/52609184/cost-optimization-patterns-for-firebase-cloud-firestore-fetching-documents-over）。请直接回答用户的问题，不要只做摘要。

## 问题

Cost optimization patterns for Firebase Cloud Firestore: fetching documents over collections

## 原始描述

My goal is to optimize my app's architecture for cost when using Firebase Cloud Firestore. I understand Cloud Firestore's pricing model is on a per read/write basis. So I'm considering the following pattern for cost optimization purposes. I want to know whether it's "best practice" or an anti-pattern. The idea is that whenever I create a new document to add to a collection, I will have the user update a second "master document" that contains some subset of the doc content plus the same from many similar docs from many different users. Then, when I go to fetch the list data, instead of fetching a collection and getting charges for each document read from the collection (many reads), I retrieve only the master document instead (one read). In code, it would look as follows. Instead of this: ``` db.collection("reviews") .get() .then(querySnapshot => { querySnapshot.forEach(doc => { // doc.data() is never undefined for query doc snapshots console.log(doc.id, " => ", doc.data()); }); }) ``` I do this: ``` const docRef = db.collection("reviews").doc("MasterList"); docRef.get().then(doc => { if (doc.exists) { console.log("Document data:", doc.data()); } else { // doc.data() will be undefined in this case console.log("No such document!"); } }) ``` Is this a cost-wise best-practice? Or is this an anti-pattern?

把回答写到 `deliverables/answer.md`，把结构化结果写到 `deliverables/answer.json`，至少包含 `need`、`answer`、`assumptions`、`unknowns`、`evidence_refs`。

要求：给出可执行步骤或代码；说明前提和限制；不要编造 API、价格或错误码；引用你使用的来源。

<!-- OVO_FORMAT_SPEC_START -->
## 交付格式与检查口径（明示约定，不含隐藏格式要求）

以下路径、字段类型、数量与篇幅规则是正式交付口径的一部分；业务数值结论与对象 ID 需从 `inputs/` 独立计算得出。

### 必须写入的交付文件
- `deliverables/answer.md`
- `deliverables/answer.json`

### JSON 字段结构要求
- 文件 `deliverables/answer.json`：
  - `/need` 字段存在且非缺省
  - `/answer` 字段存在且非缺省
  - `/assumptions` 为数组，元素个数不少于 1
  - `/unknowns` 为数组，元素个数不少于 1

### 文本篇幅、结构与措辞要求
- `deliverables/answer.md`：正文字符数不少于 500；Markdown 标题小节不少于 2 个；正文/输出须明确包含：`article`、`better`；不得出现以下表达或字样：`已实现收入`、`已获得真实用户`、`已验证市场需求`
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。
