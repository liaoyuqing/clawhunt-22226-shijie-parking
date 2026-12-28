# 石阶停车收费台 · 溪桥支付接口联调（FastAPI + React，困难）

## 背景

「石阶停车」在虚构城市临川经营三处车场：钟楼（L01，120 位）、河湾（L02，86 位）、书院（L03，54 位）。收费台是一套旧日结台：FastAPI + SQLAlchemy + SQLite 的后端、React + Vite 的前端，以及一个可本地运行的「溪桥支付」契约模拟网关。旧系统只记现金与月卡手工台账，接入溪桥支付后需要把扫码缴费、退款、日结文件、回调事件与人工核对串成一条可审计的链路。

全部机构、车场、账号、流水、手续费与文件都是虚构的合成数据；没有真实商户号、支付数据、车牌、个人信息或有效凭据。

## 手里有什么（初始 workspace）

初始工程在 workspace/shijie_parking/，能装、能启动、旧功能测试全绿：

| 路径 | 现状 |
| --- | --- |
| api/ | FastAPI + SQLAlchemy + SQLite；5 个业务模块（ledger、gateway_sync、statements、reconciliations、webhooks）加 auth/lots/audit；SQL 迁移、确定性种子：3 车场、4 角色账号、90 条旧手工台账、1,200 条 2027-04-01～30 合成缴费/退款 |
| web/ | React + Vite 旧日结台：登录、近期流水、手工台账登记、旧版对账列表 |
| mock_gateway/ | 本地溪桥模拟器：交易分页、日结 CSV、控制口（重复游标、修订版本、追加/篡改流水）与事件/并发演练脚本 |
| contracts/ | 唯一权威的公开契约：OpenAPI、签名头、CSV 规范、网关 API、环境变量、界面语义 |
| tests/ | 旧基线：登录、健康检查、现金/月卡台账、种子计数 |

初始实现只做到「能跑」：拉流水只取第一页；营业日按 UTC 切日；回调不验签、不持久去重、按到达顺序覆盖；CSV 按逗号硬切、旧版覆盖新版；对账只比交易号、退款未取负、手续费不核对；重算会清掉人工决定；确认没有版本检查，角色校验形同虚设。

## 客户三轮真实反馈（原文见 rounds/）

- 第 1 轮（业务接入）：先把溪桥交易流水拉进来，和旧现金/月卡台账并列，保留手工登记与筛选。
- 第 2 轮（财务口径）：契约升级，要接日结回调与 CSV 日结文件，按车场、日期、差异类型看明细，旧手工账不能丢。
- 第 3 轮（月末事故）：重推乱序、修订文件迟到、旧版覆盖新版、两名会计并发确认、人工核销被重算改掉，都要从机制上解决，权限由接口强制。

## 你的任务

在不破坏旧现金/月卡手工台账、登录、筛选的前提下，让收费台满足 contracts/ 的全部公开契约，并修复以下问题（可重写模块，但公开路由、响应结构与界面语义须保持一致）。

### R1 交易拉取与旧台账

1. 按车场、营业日调用 GET /v2/transactions，沿 nextCursor 拉完所有页；游标重复时去重并有界重试，不得死循环或漏单。
2. 营业日以 occurredAt 的 UTC+08:00 日期为准（2027-04-02 02:30+08:00 属于 4 月 2 日）；金额一律整数分，禁止浮点元。
3. 本地流水与旧现金/月卡台账并列展示，保留手工登记与车场/日期/类型筛选；重复同步按 txnId 幂等。

### R2 回调、日结 CSV 与对账

4. POST /webhooks/settlement：X-Timestamp 与 X-Signature 校验 HMAC-SHA256(timestamp + "." + rawBody)，与服务端时间相差超过 300 秒拒绝（401）；eventId 持久去重，同 eventId 同请求体返回旧回执，同 eventId 不同请求体 409。
5. 事件状态只进不退：AUTH 不得覆盖已 SETTLED 的交易；AUTH 流水不计入结清；部分退款新增负向流水；受影响营业日重算。
6. 读取 GET /v2/settlement-files/{date} 的 CSV：UTF-8 BOM、RFC 4180 引号逗号转义、带符号整数分、statementVersion；statementVersion 落库且只进不退（旧版 409，同版同内容幂等），导入后按受影响营业日对三个车场重算。
7. 对账按 txnId + txnType + 带符号分金额逐项匹配，退款取负，手续费必须相等，无浮点容差；差异类型为 missing_locally、local_only、amount_mismatch、fee_mismatch。
8. 页面按车场、营业日、差异类型筛选，展示明细（含人工决定状态），导出带 BOM 的差异 CSV；旧手工台账与筛选保留。

### R3 并发、审计与权限

9. 修订文件迟到或旧版覆盖新版都被拒绝；重推、乱序、并发同步不得产生重复流水或改乱已确认的账。
10. 人工确认/核销：请求必须带当前对账 version；版本不符返回 409，detail.code=version_conflict 且 detail.current 为最新对账明细；成功时 version 加一。
11. 按受影响营业日原子重算：重算保留人工决定并写审计日志，不得清掉已确认/已核销记录。
12. 角色由接口强制：收银只读（可登记旧手工台账，不可同步、不可确认）；会计与管理员可同步、可确认/核销；审计可看全量（含审计日志）但不可写；收银读审计日志 403；未登录 401。前端可隐藏按钮，但权限不能只靠隐藏。

### 契约与界面

- 契约文件：workspace/shijie_parking/contracts/openapi.yaml、signing.md、csv-format.md、gateway-api.md、env.md、ui.md。冲突时以契约与验收器为准。
- 不要修改 contracts/、tests/ 的既有断言来规避；验收器位于 verifier/，使用自带网关替身，只通过公开 HTTP 契约、持久结果与浏览器可见交互观察，不导入你的内部模块。

## 环境

- Python 3.12、Node 22 LTS；SQLite 随标准库提供；不需要外网、真实账号或真实密钥。
- 依赖版本见 workspace/shijie_parking/api/requirements.txt、mock_gateway/requirements.txt 与 web/package-lock.json。
- 运行命令（seed、API、模拟网关、前端开发/构建、旧基线测试）见 workspace/shijie_parking/README.md。

## 验收

原始验收标准：

1. 一道完整的「FastAPI + React·接口联调」题：任务说明、初始 workspace、参考解、verifier 齐全。
2. 环境能独立启动并稳定复现。
3. verifier 由工程师独立设计复核，覆盖功能与回归，含正确性检查，适用时含性能/交互。
4. 不完整实现与规避测试不通过；不同正确实现均通过。
5. 附来源与授权说明。

验收器见 verifier/README.md；关于本题包如何满足以上各条，见 task/acceptance.md 与 verification/。solution/、verifier/、provenance/、verification/ 属于出题与验收侧目录，做题时以 workspace/ 与 contracts/ 为准。
