下面是一条真实公开提问（stackoverflow，来源：https://stackoverflow.com/questions/40323430/exact-online-import-gltransactions-with-automatic-reconciliation）。请直接回答用户的问题，不要只做摘要。

## 问题

Exact Online import GLTransactions with automatic reconciliation

## 原始描述

I am using our query tool to generate XML files for the topic `GLTransactions` of the XML API of Exact Online. The input for these files are XML Audit Files coming from Twinfield (XAF 3.1 format). Since Exact Online has a mixed ledger and lots of constraints, it is not possible to directly load the bank entries. Instead, the bank transactions are posted into a separate General Ledger account of Exact Online with a separate journal as a first step when loading the XML Audit Files from Twinfield. In the next step, the contents in Exact Online of the reserved General Ledger account are posted in the banking journal. Exact Online itself generates the other half as associated transaction lines for the banking general ledger. The query used to generate the bank entries is: ``` create or replace table bank@inmemorystorage as select case when substr(tle.description, 1, instr(tle.description, '/') - 1) = 'BNK' then '20' when substr(tle.description, 1, instr(tle.description, '/') - 1) = 'BNK2' then '21' else '??' end txn_journalcode , txn.financialyear txn_financialyear , txn.financialperiod txn_financialperiod , txn.entrynumber txn_entrynumber , txn.date txn_date , tle.date tle_date , tle.linenumber tle_linenumber , substr(tle.description, instr(tle.description, '/') + 1, instr(tle.description, ':') - instr(tle.description, '/') - 1) tle_glaccountcode_target , substr(tle.description, instr(tle.description, ':') + 2) tle_description , trim(tle.accountcode) tle_accountcode , tle.glaccountcode glaccountcode_source , tle.amountdc tle_amountdc , tle.vatcode tle_vatcode , tle.yourref tle_yourref from exactonlinerest..transactionlines tle join exactonlinerest..transactions txn on tle.entryid = txn.entryid where tle.glaccountcode like '290%' and substr(tle.description, instr(tle.description, '/') + 1, instr(tle.description, ':') - instr(tle.description, '/') - 1) not like '11%' /* Not a bank account. */ order by tle.entrynumber , tle.linenumber select 'GLTransactions\99-Interim-empty.xml' filename , stg.fileprefix || chr(13) || '' || xml || chr(13) || '' || stg.filepostfix filecontents from ( select listagg ( chr(13) || '' || chr(13) || '' || chr(13) || '' || substr(xmlencode(txn_date), 1, 10) || '' || chr(13) || xml || chr(13) || '' , '' ) xml from ( select txn_date , txn_journalcode , txn_financialyear , txn_financialperiod , txn_entrynumber , listagg ( chr(13) || '' || chr(13) || '' || substr(xmlencode(tle_date), 1, 10) || '' || chr(13) || '' || chr(13) || '' || chr(13) || '' || case when tle_description is not null then chr(13) || '' || xmlencode(tle_description) || '' end || case when tle_accountcode is not null then chr(13) || '' end || chr(13) || '' || '' || '' || -1 * tle_amountdc || '' || case when tle_glaccountcode_target like '4%' then '' /* GB = No VAT. */ else '' end || '' || chr(13) || '' , '' ) xml from bank@inmemorystorage group by txn_date , txn_journalcode , txn_financialyear , txn_financialperiod , txn_entrynumber ) ) join settings@inmemorystorage stg on 1=1 ``` In the column `tle_yourref` in `bank@inmemorystorage` there is a comma-separated list of associated sales/purchase invoices. When manually entering the General Ledger transaction on the bank journal, the contents of your ref are populated by the reconciliation window. However, when I export the XML file from Exact Online with transactions, the your ref is missing. At this moment I seem uncapable to automatically reconcile through an XML or REST API of Exact Online these transactions in the bank journal. As a workaround you can select each individual account in Reconciliation window (they practically all amount to EUR 0) and then choose Automatic reconciliation. But there are too many accounts to do it with each conversion from Twinfield to Exact Online. Is there an alternative way to associate invoices with the bank transactions through an API (REST or XML) of Exact Online?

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
- `deliverables/answer.md`：正文字符数不少于 500；Markdown 标题小节不少于 2 个；正文/输出须明确包含：`put invoice entrynumber here`、`MatchSets`；不得出现以下表达或字样：`已实现收入`、`已获得真实用户`、`已验证市场需求`
<!-- OVO_FORMAT_SPEC_END -->

### Schema 字段约束

除非上方已固定给出 `/schema` 取值，所有 JSON 交付物不要自行添加 `schema` 字段，不得自造 Schema URI。
