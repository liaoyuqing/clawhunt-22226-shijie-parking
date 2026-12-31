# 独立复核报告 · reviewer-22226 · 订单 22226

- 复核角色：独立复核代理 reviewer-22226（ClawHunt 订单 22226 题包，非人类工程师署名）
- 会话 id：239d6d4e-afbf-4210-9adb-f7844ae351a7（与 `reviewer-session-id.txt` 一致）
- 日期：2026-12-31
- 对应条线：验收第 3 条「verifier 由工程师独立设计复核，覆盖功能与回归，含正确性检查，适用时含性能/交互」

## 1. 复核范围

本次复核在不阅读参考解源码、不参考旧 verifier 断言的前提下，仅依据任务书、公开契约与初始 workspace 的公开说明，自行推导用例与预期，写出一套独立的黑盒 verifier（`independent-review/verifier/`），并在两份黑盒运行时上真实执行：

| AC3 维度 | 覆盖用例 | 说明 |
| --- | --- | --- |
| 功能 | contract_rbac 2、ingest 5、webhook_statements 6、decisions_audit 4 | R1 分页/重复游标/幂等/UTC+08 营业日/整数分；R2 验签与时间窗、eventId 持久去重、状态单调与退款负向、日结 CSV、版本只进不退、四类差异、三车场重算；R3 version 必填、409 携 detail.current、并发一成一败、重算保留人工决定并写审计、四角色接口权限矩阵 |
| 回归 | legacy_regression 3 + `legacy-baseline.log` | 旧现金/月卡手工台账 90 条、手工登记、车场/日期/类型筛选、种子 1200 行，经同步/日结/重算后不丢；另在参考解黑盒上执行其自带的 4 个旧基线测试 |
| 正确性 | 全部用例的断言信息 | 每条失败均打印「期望 vs 实际」（如「角色 cashier 同步流水期望 403，实际 200」「整月同步应恰好 180 次，实际 90 次」）；无浮点容差，金额一律整数分比较 |
| 交互 | test_ui.py 8 个（Playwright + Chromium） | 登录/角色显示/导航/退出、对账筛选与明细区、按角色可见的确认/核销按钮、UI 确认落库与版本冲突 role=alert 并刷新、带 BOM 差异 CSV 导出、收银手工台账与 REFUND 筛选负号、审计只读与审计日志页、401 回登录区与 403 无权限 |
| 适用性能 | test_performance.py 2 个 | 整月 90 车场日/1200 行在 page_size=7 下每页恰一次网关请求（180 次），重复整月在预算内；单车场日请求数最小化、日结导入一次文件后影响车场重算、同版幂等不重算，单项操作在宽松时间预算内 |

网络观察面：被测应用只经公开 HTTP 路由、HMAC 签名 webhook、独立实现的网关替身（`verifier/gateway_stub.py`）与浏览器可见交互被观察；不 import 被测应用模块，不读其 api 源码、web/src 或 mock_gateway 源码。

## 2. 读过的依据清单

逐路径（均为 `independent-review/inputs/` 下的只读副本，或本目录交底）：

- `independent-review/BRIEF.md`（本次复核交底）
- `independent-review/inputs/task/README.md`
- `independent-review/inputs/task/acceptance.md`
- `independent-review/inputs/task/rounds/r1.md`、`r2.md`、`r3.md`
- `independent-review/inputs/contracts/openapi.yaml`
- `independent-review/inputs/contracts/signing.md`
- `independent-review/inputs/contracts/csv-format.md`
- `independent-review/inputs/contracts/gateway-api.md`
- `independent-review/inputs/contracts/env.md`
- `independent-review/inputs/contracts/ui.md`
- `independent-review/inputs/initial-workspace-README.md`（初始 workspace 公开 README：角色账号、命令、种子输出、环境变量）
- 黑盒运行时输出的数据夹具（seed 摘要与 `gateway_transactions.json`）作为期望值来源

**独立性声明**：未阅读 `solution/` 下任何文件；未阅读旧 `verifier/` 的任何文件或测试断言、旧验证日志、`provenance/authoring.md`；未阅读两份黑盒副本的 `api/**/*.py`、`web/src/**`、`mock_gateway/*.py` 源码。本报告全部预期均从 task、contracts 与公开数据夹具自行推导，未把旧 verifier 断言作为预期来源。对旧 verifier 覆盖仅按验收文档的描述了解其条线（不与本次断言比对）。

## 3. 复核环境与方法

- Python 3.12.10、pytest 8.3.4、httpx 0.28.1、Playwright 1.64.1（Chromium），见 `verifier/requirements.txt`。
- 每个用例：复制被测副本到独立工作目录 → `python -m app.seed` 重置种子 → 启动独立网关替身（随机端口，内存注入分页大小/重复游标/日结版本与修订 CSV）→ `uvicorn app.main:app` 随机端口启动被测应用 → 四角色登录后经 HTTP / 浏览器测试；用例之间不共享数据目录、端口或网关状态。
- 网关替身与 runner 位于 `independent-review/verifier/`，运行方式见 `verifier/README.md`。

## 4. 执行命令与原始日志

以下均在仓库根执行（`<VENV_PYTHON>` 为已装 fastapi/uvicorn/httpx/pytest/playwright 的解释器）：

```
<VENV_PYTHON> independent-review/verifier/run_verifier.py --target ref
<VENV_PYTHON> independent-review/verifier/run_verifier.py --target initial
```

| 日志（仓库相对路径） | 内容 | 结果 | 退出码 |
| --- | --- | --- | --- |
| `independent-review/logs/ref-run.log` | 参考解黑盒全量（最终版；含 UI 等待竞态修正） | 30 passed / 0 failed，261.86s | 0 |
| `independent-review/logs/initial-run.log` | 初始 workspace 黑盒反向对照全量 | 3 passed / 27 failed，315.05s | 1 |
| `independent-review/logs/legacy-baseline.log` | 参考解黑盒自带的旧基线 4 个测试（`tests/` 下 `test_legacy_ledger.py`） | 4 passed，3.17s | 0 |
| `independent-review/logs/ref-rerun-fixed.log` | 过程中一次仅跑 `test_ingest.py` 的调试记录（参考解刷新前：2 failed / 4 passed） | 历史中间态，非最终结论 | 1 |

说明：日志中的环境相关绝对路径已替换为 `<IR_ROOT>`、`<VENV_PYTHON>`、`<VENV_SITE_PACKAGES>`、`<run-dir>` 记号（仅这些路径行），pytest 的用例结果行、断言信息、总结行、退出码均逐字保留。`legacy-baseline.log` 的 nodeid 中的原根目录设备路径同样以 `<run-dir>` 表示（命令以空配置文件运行，故 nodeid 显示为 `<run-dir>/test_legacy_ledger.py::...`）。

## 5. 用例 × 预期 × 实际结果（30 个）

### 5.1 `tests/test_contract_rbac.py`（2 个；参考解 2/2 通过；初始 1 通过 / 1 失败）

| # | 用例 | 来源 | 期望 | 参考解实际 | 初始实际 |
| --- | --- | --- | --- | --- | --- |
| 1 | `test_health_login_shell_and_anonymous_401` | task R3.12；初始 README | `/api/health` 200；错误密码 401、正确登录 200 并返回角色；`/api/auth/me` 匿名 401、登录后可读；根路径返回登录壳；匿名访问业务 API 401 | PASS | PASS（旧基线登录/健康检查仍在） |
| 2 | `test_role_matrix_is_enforced_by_api` | task R3.12；`openapi.yaml` | 四角色权限矩阵由接口强制：收银可读流水/对账、可登记手工台账，不可同步（403）、不可确认（403）；会计/管理员可同步、可确认/核销；审计可读全量含审计日志但写操作 403；收银读审计 403 | PASS | FAIL：收银同步期望 403，实际 200（角色校验形同虚设） |

### 5.2 `tests/test_decisions_audit.py`（4 个；参考解 4/4 通过；初始 0 通过 / 4 失败）

| # | 用例 | 来源 | 期望 | 参考解实际 | 初始实际 |
| --- | --- | --- | --- | --- | --- |
| 3 | `test_decision_version_required_and_conflict_returns_current` | task R3.10；`openapi.yaml` | 缺 version → 422；version 不符 → 409 且 `detail.code=version_conflict`、`detail.current` 为最新明细；成功 version+1 | PASS | FAIL：缺少 version 期望 422，实际 200 |
| 4 | `test_concurrent_two_accountants_one_wins_one_409` | task R3.10、R3.9 | 两会计同 version 并发确认恰一 200、一 409，无丢失更新，仅留一条审计 | PASS | FAIL：期望 [200, 409]，实际 [200, 200] |
| 5 | `test_recompute_preserves_decisions_and_writes_audit_including_recompute` | task R3.11 | 新版日结重算保留 CONFIRMED/COMPLETED 人工决定，并写审计（含重算动作）；审计可按条件过滤 | PASS | FAIL：导入日结期望 HTTP 200，实际 422 `invalid_statement`（cannot parse statement row） |
| 6 | `test_reconciliations_list_filters_and_summary_consistency` | task R2.8；`openapi.yaml` | 列表按 lotCode/businessDate/diffType 过滤；汇总字段与明细一致（localFeeFen 为带符号 feeFen 之和） | PASS | FAIL：导入 D2 日结 422 `invalid_statement` |

### 5.3 `tests/test_ingest.py`（5 个；参考解 5/5 通过；初始 1 通过 / 4 失败）

| # | 用例 | 来源 | 期望 | 参考解实际 | 初始实际 |
| --- | --- | --- | --- | --- | --- |
| 7 | `test_pagination_follows_all_pages` | task R1.1；`gateway-api.md` | 沿 nextCursor 拉完某日 40 行（page_size=7，pulled=40） | PASS | FAIL：期望 pulled=40，实际 7 |
| 8 | `test_repeated_cursor_is_bounded` | task R1.1；`gateway-api.md`（重复游标） | 网关重复返回同一游标时有界收敛、不死循环且不漏单（pulled=13） | PASS | FAIL：期望 pulled=13，实际 5 |
| 9 | `test_sync_by_txid_is_idempotent_and_filters_kept` | task R1.1、R1.3 | 重复同步按 txnId 幂等（不新增重复、total 不变）；车场/日期/类型筛选保留 | PASS | PASS（旧实现已按 txnId 跳过重复） |
| 10 | `test_business_date_is_utc_plus_8_and_float_rejected` | task R1.2 | occurredAt 2027-04-12T16:30Z 归入 2027-04-13；手工台账浮点/字符串/布尔金额（12.5、100.5、"12.5"、"100.5"、"100"、true）→ 422 | PASS | FAIL：16:30Z 期望归 2027-04-13，实际 `2027-04-12`（按 UTC 切日） |
| 11 | `test_webhook_rejects_non_integer_amount` | task R1.2；`openapi.yaml` webhook data amountFen/feeFen integer；`signing.md`「金额与手续费口径」 | 回调 JSON 中非整数分 amountFen/feeFen（100.5）必须 400/422，不得截断/四舍五入后落库；整数分基线 200 | PASS（参考解刷新后） | FAIL：实际 HTTP 200，落库 amountFen=100 |

### 5.4 `tests/test_legacy_regression.py`（3 个；参考解 3/3 通过；初始 1 通过 / 2 失败）

| # | 用例 | 来源 | 期望 | 参考解实际 | 初始实际 |
| --- | --- | --- | --- | --- | --- |
| 12 | `test_seed_shape_and_manual_ledger_baseline` | task R1.3；初始 README 种子 | 种子 3 车场、90 条旧手工台账、1200 行（含 REFUND 150）、现金/月卡类型，车场/日期/类型过滤正确 | PASS | PASS |
| 13 | `test_manual_ledger_registration_and_validation` | task R1.3、R3.12；`ui.md` 手工台账区 | 收银登记现金/月卡 201 且列表可查；非法载荷 422；审计用户登记 403 | PASS | FAIL：审计登记期望 403，实际 201 |
| 14 | `test_legacy_data_survives_sync_statement_and_recompute` | task R1.3、R2.8、R3.11 | 同步/日结/重算后手工台账 91 条、total 仍 1200、REFUND 150、2027-04-01 共 40 行、L01 420 行不丢；审计可读且含 statement/reconcil 动作 | PASS | FAIL：导入日结 422 `invalid_statement` |

### 5.5 `tests/test_performance.py`（2 个；参考解 2/2 通过；初始 0 通过 / 2 失败）

| # | 用例 | 来源 | 期望 | 参考解实际 | 初始实际 |
| --- | --- | --- | --- | --- | --- |
| 15 | `test_perf_full_month_sync_request_count_is_constant_and_bounded` | task R1.1；`gateway-api.md` | page_size=7 整月（90 车场日、1200 行）每页恰一次请求共 180 次（非逐条）；重复整月仍 180 次、total 仍 1200；单次预算 < 300 秒 | PASS（实测单次整月约 77s，两次均 < 300s） | FAIL：期望 180 次，实际 90 次（旧实现每车场日只取第一页） |
| 16 | `test_perf_day_sync_statement_recompute_and_decisions_are_snappy` | task R1.1、R2.6、R2.7 | 单车场日同步请求数 = ceil(n/7)、pulled=n；日结一次文件并重算受影响 3 车场；同版重导 200 `applied=false`、recomputed 为空；新版触发重算；明细/决定每项 < 30 秒 | PASS | FAIL：单车场日同步期望 2 次请求，实际 1 次；日结导入 422 |

### 5.6 `tests/test_ui.py`（8 个，Playwright + Chromium；参考解 8/8 通过；初始 0 通过 / 8 失败）

| # | 用例 | 来源 | 期望 | 参考解实际 | 初始实际 |
| --- | --- | --- | --- | --- | --- |
| 17 | `test_ui_login_roles_navigation_and_logout` | `ui.md` 登录/主导航 | 可访问名称 用户名/密码/登录；四角色登录后显示当前角色；导航含 对账/流水台账/审计日志；退出回登录区 | PASS | FAIL：登录后等当前角色文本 20s 超时（旧界面不显示当前角色） |
| 18 | `test_ui_reconcile_filters_and_detail_area` | `ui.md` 对账页 | 筛选 form 含 车场/营业日/差异类型/查询；行按钮文本含车场编码与营业日（形如 `L02 2027-04-01`）；明细区含 对账版本、日结版本、本地/网关结清额与手续费、差异表各列 | PASS | FAIL：登录后等当前角色文本超时（旧界面无角色显示） |
| 19 | `test_ui_decision_buttons_visibility_by_role` | `ui.md` 对账页差异行按钮 | 会计/管理员可见 确认、核销；收银/审计不可见但可见 导出差异 | PASS | FAIL：同 #18（旧界面缺角色显示与明细区） |
| 20 | `test_ui_confirm_writes_decision_and_version_conflict_refreshes` | `ui.md` 对账页版本冲突；task R3.10 | UI 确认落库并由 API 可读；另一会话改 version 后旧 UI 再确认出现 role=alert 含 版本冲突、明细刷新为最新版本、再确认成功且 version+1 | PASS | FAIL：同 #18 |
| 21 | `test_ui_export_diff_csv_bom_header_and_rows` | `ui.md` 导出差异；`csv-format.md` BOM | 下载 CSV 带 BOM、9 列头 `diffKey,diffType,txnId,txnType,localSignedFen,gatewaySignedFen,localFeeFen,gatewayFeeFen,decision`、行数=当前 diffCount、decision 列有值 | PASS | FAIL：同 #18 |
| 22 | `test_ui_cashier_registers_manual_ledger_and_refund_filter` | `ui.md` 流水台账页 | 收银在手工台账 form 登记现金/月卡成功且列表刷新出现新记录；类型筛选 REFUND 显示 150 行且金额带负号 | PASS | FAIL：收银登录后等角色文本 15s 超时 |
| 23 | `test_ui_auditor_readonly_and_audit_log_page` | `ui.md` 审计日志页/手工台账 | 审计视角 登记 按钮 disabled，强制点击也不落库；审计日志页表格表头含 时间/操作者/动作/车场/营业日/差异键/详情，行数 = `GET /api/audit` 的 total；收银访问审计日志页显示 无权限 | PASS | FAIL：管理员/会计日结导入+核销后应有审计记录，实际 0 条（assert 0 >= 2） |
| 24 | `test_ui_401_returns_to_login_and_403_shows_no_permission` | `ui.md` 错误展示 | 数据接口返回 401 时页面回到登录区；403 时显示 无权限 | PASS | FAIL：登录助手等角色文本超时 |

### 5.7 `tests/test_webhook_statements.py`（6 个；参考解 6/6 通过；初始 0 通过 / 6 失败）

| # | 用例 | 来源 | 期望 | 参考解实际 | 初始实际 |
| --- | --- | --- | --- | --- | --- |
| 25 | `test_webhook_signature_and_time_window` | task R2.4；`signing.md` | HMAC-SHA256(timestamp + "." + 原始请求体字节)；缺签名/错签名/时间偏差超 300 秒 → 401；窗内正确签名接受 | PASS | FAIL：缺少签名头期望 401，实际 200 |
| 26 | `test_webhook_event_id_dedupe_persists_across_restart` | task R2.4 | 同 eventId 同体返回旧回执且不重复生效；同 eventId 异体 409；重启后去重持久 | PASS | FAIL：同 eventId 异体期望 409，实际 200（`accepted:true, applied:true`） |
| 27 | `test_event_status_monotonic_auth_settled_refund` | task R2.5 | SETTLED 不被迟到 AUTH 降级；AUTH 不计入结清；部分退款新增负向流水并触发受影响营业日重算 | PASS | FAIL：前置日结导入 422 `invalid_statement` |
| 28 | `test_statement_csv_bom_crlf_quotes_signed_fen_and_version` | task R2.6；`csv-format.md` | 日结 CSV 的 UTF-8 BOM、CRLF、RFC 4180 引号逗号、带符号整数分、statementVersion 落库并可读 | PASS | FAIL：导入带引号逗号的日结 CSV 422 `invalid_statement` |
| 29 | `test_statement_version_monotonic_and_idempotent` | task R2.6、R3.9 | statementVersion 只进不退：同版同内容 200 `applied=false`；同版异内容 409；旧版 409；新版触发重算 | PASS | FAIL：首次导入 v3 422 `invalid_statement` |
| 30 | `test_statement_diff_types_and_signed_fen` | task R2.7 | 按 txnId + txnType + 带符号分逐项匹配，无浮点容差；四类差异 missing_locally / local_only / amount_mismatch（含 1 分）/ fee_mismatch，退款取负 | PASS | FAIL：导入构造的差异日结 422 `invalid_statement` |

### 5.8 汇总

| 目标 | 通过 | 失败 | 耗时 | 退出码 | 日志 |
| --- | --- | --- | --- | --- | --- |
| ref（参考解黑盒） | 30 | 0 | 261.86s | 0 | `independent-review/logs/ref-run.log` |
| initial（初始 workspace 黑盒） | 3 | 27 | 315.05s | 1 | `independent-review/logs/initial-run.log` |
| ref 自带旧基线 `tests/` | 4 | 0 | 3.17s | 0 | `independent-review/logs/legacy-baseline.log` |

初始通过的三条为旧能力基线（健康检查与登录、按 txnId 幂等同步、种子与旧手工台账形状），符合初始 workspace 「旧功能全绿、新需求未实现」的定位；其余 27 条失败均落在 R1.1/R1.2、R2.4–R2.7、R3.9–R3.12 与界面/交互上，反向对照成立。

## 6. 发现的问题与处理

发现按严重度排序，均先在真实运行中暴露、记录后由交付侧修复并复跑确认。

### F1（高，参考解 + 公开契约）webhook 接受 JSON 数值浮点金额并截断落库

- 条款：task R1.2「金额一律整数分，禁止浮点元」；`openapi.yaml` webhook data 的 amountFen/feeFen 为 integer。
- 现象（参考解首次全量）：向 `/webhooks/settlement` 发送合法签名事件，data.amountFen = 100.5（JSON 数值浮点），期望 400/422；实际 HTTP 200，落库 txn amountFen=100（被截断）。
- 处理：交付侧刷新参考解黑盒（新增金额整型校验），复跑 `test_webhook_rejects_non_integer_amount` 通过。

### F2（高，参考解 + 公开契约）手工台账数字字符串/布尔金额被强转接受

- 条款：同上；`openapi.yaml` 手工台账 amountFen 为 integer。
- 现象：手工台账登记 amountFen 为字符串 "100" 时，Pydantic 强转后 201 落库；同批 "100.5"、true 亦被接受。期望 422。
- 处理：交付侧刷新参考解黑盒（严格整型校验），复跑 `test_business_date_is_utc_plus_8_and_float_rejected` 通过。

### F3（中，公开契约缺口 + 网关夹具 + 参考解）REFUND 回调手续费符号未归一

- 条款：task R2.5「部分退款新增负向流水」、R2.7「退款取负」；`signing.md` 原只写金额带符号，未写手续费如何归一。
- 现象：REFUND 事件 data.feeFen 传正数 7 时，服务端落库正值 +7，而本地流水与日结比较的 REFUND 手续费应为负向。
- 处理：交付侧在 `contracts/signing.md` 增补「金额与手续费口径」（data.feeFen 由服务端按 txnType 归一：PAY 取绝对值、REFUND 取负绝对值；整数分校验失败返回 400/422；拉取 items 非整数分 502），同步修正网关夹具退款场景为负、参考解按 txnType 归一。复核按新契约以输入 feeFen=+7、期望落库 -7 复跑通过。

### F4（低，复核自身测试缺陷，非被测缺陷）

- 并发用例：截断读 JSON 导致 JSONDecodeError、传输异常未捕获 → 改为完整 4000 字符并在 try 内解析、传输异常记 (0, transport error)。
- 对账列表用例：`get_recon` 缺 app 参数 → 已修。
- localFeeFen 汇总：把已带符号的 REFUND feeFen 又取负（期望 169 实际 155）→ 改为带符号求和，与契约一致。
- 401 界面用例：对已激活的「对账」导航再次点击不重发请求 → 改为先切到「流水台账」再拦截数据请求并回到「对账」。
- 回归用例：字符串内引号语法错误 → 已修。
- 版本冲突界面用例（`test_ui_confirm_writes_decision_and_version_conflict_refreshes`）等待竞态：原以 `page.get_by_text("已确认").first.wait_for(...)` 作为确认完成的信号，但页面对账列表表头/状态文字本身含「已确认」，会立即命中，高负载下随后的 GET 可能先于 POST /decisions 落地，读到旧 version（期望 v0+1 实际 v0）。已改为用 `page.expect_response` 包住点击并断言 POST /decisions 的 HTTP 状态（200/409），随后轮询 GET 直到 version 达到预期（有界超时），再断言行内状态与版本；冲突段与刷新后重试同样按响应状态 + 版本轮询。修正后在参考解上单独连跑 3 次均通过（约 9 秒/次）；全量复跑见下。
- 过程中曾因参考解与契约不一致短暂放宽退款输入与手工台账断言；在 F1–F3 修复并刷新契约后，已恢复为严格预期（退款输入 +7 期望 -7；手工台账 "100"/"100.5"/true 均拒）。

### 参考解复跑轨迹（如实记录）

| 阶段 | ref 结果 | 原因 |
| --- | --- | --- |
| 首次全量 | 25 passed / 4 failed | 2 条为自身测试缺陷（F4），2 条为被测缺陷 F1 与 F3 |
| 修正自身用例后 | 29 passed / 1 failed | F2（手工台账 "100" 返回 201） |
| 参考解与契约刷新后 | 30 passed / 0 failed | 最终 `logs/ref-run.log` |
| 集成方在从零重建的黑盒上复跑发现 UI 等待竞态（F4 最后一项） | 1 failed / 29 passed（集成方日志） | 复核方修正 `tests/test_ui.py` 的等待方式后重跑 |
| 竞态修正后全量重跑（ref / initial） | 30 passed / 0 failed；3 passed / 27 failed | 最终 `logs/ref-run.log`（261.86s，退出码 0）、`logs/initial-run.log`（315.05s，退出码 1） |

## 7. 限制与未覆盖项

- 仅黑盒观察：只通过公开 HTTP 路由、签名 webhook、独立网关替身与浏览器可见交互判断；未直接检查 SQLite 内部结构、事务隔离级别或 SQL 实现，因此并发验证是近似并发（两会计同版本近同时提交），不构成对数据库锁机制的证明。
- 性能预算为宽松相对断言（整月同步每页恰一次请求、单次 < 300 秒；单项操作 < 30 秒），目的是发现「逐条请求/逐条重算」这类数量级缺陷，不用于精确基准；实际耗时随机器负载波动，ref 实测单次整月约 77 秒。
- 未覆盖浏览器跨域/IE、无障碍完整审计、移动端布局、视觉样式（契约只约定可见文案与 ARIA 角色）。
- 未覆盖支付真实网络、真实证书、真实密钥；全部签名均为测试用自定密钥在本地计算，测试数据全部为合成数据；不使用任何真实凭据、证书或个人信息，署名不写人类姓名/邮箱/联系方式。
- 未读取被测实现源码，也未使用其自带 mock_gateway；网关替身按 `gateway-api.md` 与 `csv-format.md` 独立实现。
- 中文 CSV 字段以 UTF-8 字节比较；未测试非 UTF-8 编码。
- 界面用例的确认/冲突断言以真实的 POST /decisions 响应状态与有界版本轮询为准，不再依赖页面文本出现时机；即便如此，界面 20 秒级元素等待在极端负载下仍可能触发 Playwright 超时（初始 workspace 上的多条 UI 失败即由此暴露缺失功能）。
- 日志为一次性真实运行输出；不同机器/负载下耗时与个别超时类失败可能存在波动。

## 8. 结论

- 参考解黑盒：30/30 通过，退出码 0；覆盖 task R1–R3 与 6 份公开契约的功能、回归、正确性、交互与适用性能断言，未发现未处理的偏差。
- 初始 workspace 黑盒：3 通过 / 27 失败，退出码 1；仅旧能力基线通过，新需求（分页、UTC+08、验签、去重、CSV、版本、差异类型、重算保留决定、版本冲突、角色强制、界面交互）全部被反向暴露，说明本复核具备区分度。
- 参考解自带的旧基线 4 个测试在参考解黑盒上全部通过，旧语义未破坏。
- 复核过程中发现并已闭环 3 项真实缺陷/契约缺口（F1、F2、F3）与若干自身测试缺陷（F4）；修复后复跑全绿。

独立复核代理 reviewer-22226 + 会话 id 239d6d4e-afbf-4210-9adb-f7844ae351a7 · 2026-12-31
