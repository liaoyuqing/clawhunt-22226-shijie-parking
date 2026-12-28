# 参考解设计说明

## 结构

参考解只覆盖下列文件（solution/apply.py 复制到初始 workspace）：

| 文件 | 作用 |
| --- | --- |
| api/app/timeutil.py | 营业日统一为 UTC+08:00 日历日；时间戳输出带 +08:00 |
| api/app/gateway_client.py | 沿 nextCursor 拉全量；txnId 去重；同一游标连续重复时有界重试（最多 3 次），回环游标即停 |
| api/app/deps.py | require_roles 真正校验角色并返回 403 |
| api/app/lock.py | 进程级可重入写锁，串行化 SQLite 写事务 |
| api/app/statements.py | 标准 csv 解析（utf-8-sig）、11 列校验、带符号整数分、版本只进不退、整日重算、审计 |
| api/app/webhooks.py | HMAC-SHA256(timestamp+"."+rawBody)、300 秒窗、eventId 持久去重、状态秩 AUTH<SETTLED、退款负向、重算与审计 |
| api/app/reconcile.py | 四类差异精确匹配、重算保留人工决定、决策带版本冲突与 409 最新状态、审计 |
| api/app/routers/sync.py | 角色校验、批量拉取与事务落库、版本化导入、409/422 错误映射 |
| api/app/routers/reconciliations.py | 列表/明细/决策接口与 RBAC、冲突响应体 |
| api/app/routers/webhooks.py | 写锁内处理回调并按结果提交或回滚 |
| api/app/routers/ledger.py | 手工台账登记加写锁；其余同旧版 |
| web/src/App.tsx、styles.css | 新对账页（筛选、明细、确认/核销、冲突提示与刷新、导出）、保留流水与手工台账、审计页 |

## 核心数据流

1. 同步：HTTP 拉取在数据库事务之外完成；拿到一个或多个（车场, 营业日）的全部交易后，在写锁内按 txnId 幂等 upsert。写入的 business_date 一律由 occurredAt 换算 UTC+08:00 得到，不信任调用参数。若该营业日已有日结文件，则对每个受影响的（车场, 营业日）重算。
2. 回调：先验签（原始字节参与 HMAC），再按 eventId 查 webhook_events。同 hash 直接返回持久化的回执；不同 hash 409。新事件按状态秩更新交易：AUTH 不能覆盖 SETTLED；AUTH-only 流水落库但不计入对账。每条事件都写 audit_log，处理与回执在同一事务提交。
3. 日结导入：解析为行对象后才进入写事务。同日 version 较小 409 stale_statement_version，同版同内容 200 applied=false，同版异内容 409 statement_version_conflict；更高版本才替换 statement_rows/statement_files 并重算所有车场。content_hash 为原始字节 sha256。
4. 对账：本地取 status=SETTLED 的流水（PAY 为正、REFUND 为负），日结取 status=SETTLED 的行（CSV 已带符号）。按 txnId 合并：仅日结有 missing_locally；仅本地有 local_only；两者都有但类型或带符号分不同 amount_mismatch；类型与分金额一致但手续费不同 fee_mismatch。全部整数运算。
5. 重算：针对一个（车场, 营业日）删除并重建 reconciliation_diffs，更新汇总与新版本号（旧版 +1）；manual_decisions 表按 (车场, 营业日, txnId) 保留不动，详情按 diffKey 关联当前决定；无对应当前差异的决定仍保留在 decisions 列表与审计中。
6. 确认/核销：接口强制角色（会计、管理员）；必须带 version。一致时在同一事务内 version+1、写/更新 manual_decisions、写 audit_log；不一致抛 409，响应 detail.current 为最新明细。所有写请求在 WRITE_LOCK 内串行，SQLite 不会出现两笔并发写互相覆盖。

## 并发模型与等价实现

参考解选择「进程级写锁 + 事务」：SQLite 单写者，所有写接口竞争同一 RLock，冲突检查与更新天然互斥；收银/审计的并发读不受影响。

solution/variants/cas/ 提供第二个正确实现：确认接口不使用写锁，改为条件更新 UPDATE ... WHERE version = :expected（rowcount=0 视为冲突），遇到 SQLite 忙或快照冲突则回滚重试，重读最新版本后返回 409。两个实现都满足公开契约，verifier 不检查锁或 SQL 写法，二者均应全绿（见 verification/ac4-variant-cas.txt）。

## 权限矩阵

| 动作 | cashier | accountant | auditor | admin |
| --- | --- | --- | --- | --- |
| 查看车场/流水/手工台账/对账/审计明细 | 是 | 是 | 是 | 是 |
| 新增手工台账 | 是 | 是 | 否（403） | 是 |
| 同步交易/导入日结 | 否（403） | 是 | 否（403） | 是 |
| 确认/核销差异 | 否（403） | 是 | 否（403） | 是 |
| 查看审计日志 | 否（403） | 是 | 是 | 是 |

前端按角色隐藏/禁用按钮只是体验；接口始终以 401/403/409 为准。

## 前端

单页三段：对账（默认）、流水台账、审计日志。对账页查询串支持 lotCode、businessDate、diffType；明细展示对账版本、日结版本、汇总、差异表与人工决定；会计/管理员每行有确认与核销按钮；409 时显示 role=alert 的「版本冲突」提示并采用响应里的 current 刷新。导出使用当前明细在浏览器生成带 BOM 的 CSV（列：diffKey,diffType,txnId,txnType,localSignedFen,gatewaySignedFen,localFeeFen,gatewayFeeFen,decision）。流水台账保留原有交易筛选与手工登记。审计页对收银显示 403 提示。

## 不改的内容

公开路由与响应结构保持初始契约；旧现金/月卡的业务逻辑、数据与测试保持；verifier 与 contracts 不改。
