# 独立复核 verifier（reviewer-22226）

本目录是一套**独立黑盒复核器**：它只通过公开 HTTP 契约、签名 webhook、独立网关替身与浏览器界面
观察被测实现，不 import 被测应用的任何模块，也不复用原仓库 verifier 的断言或代码。

## 运行方式

```
<IR_PYTHON> run_verifier.py --target ref
<IR_PYTHON> run_verifier.py --target initial
<IR_PYTHON> run_verifier.py --target ref --tests tests/test_ui.py
<IR_PYTHON> run_verifier.py --target ref --tests tests/test_ui.py::test_ui_login_roles_navigation_and_logout
```

`--tests` 后的参数原样交给 pytest；`--keep`（或环境变量 `IR_KEEP=1`）保留每个用例的工作副本以便排查。
runner 以真实 pytest 退出码退出（0 = 全通过，1 = 有失败，2 = 收集错误）。

每个用例都会：复制 `<IR_BLACKBOX>/<target>/shijie_parking` 到独立工作目录（忽略 node_modules、__pycache__、runtime），
用 `IR_PYTHON` 执行 `python -m app.seed` 重置种子数据，启动一个独立的网关替身（随机端口），再以
`uvicorn app.main:app --host :: --port <随机端口>` 启动被测应用；登录四个公开账号后通过 HTTP/浏览器测试。
用例之间不共享数据目录、端口或网关状态。

## 环境变量（均可选）

| 变量 | 含义 | 默认 |
| --- | --- | --- |
| `IR_BLACKBOX` | 含 `ref/shijie_parking` 与 `initial/shijie_parking` 两份被测副本的目录 | `<本目录>/../blackbox` |
| `IR_PYTHON` | 用来 seed 与启动被测应用的 Python 解释器（需已装 fastapi/uvicorn 等运行依赖与 pytest/httpx/playwright） | 运行 runner 的解释器 |
| `IR_TARGET` | `ref` 或 `initial`，`--target` 优先 | `ref` |
| `IR_RUNS` | 每个用例工作副本的根目录 | `<本目录>/runs` |
| `IR_KEEP` | `1` 保留工作副本；空/`0` 结束时清理 | 空 |

被测副本内部的 web/dist 已构建，界面用例直接访问应用根路径 `/`；runner 不依赖应用目录外的任何文件。

## 目录

- `run_verifier.py`：runner（设好环境变量后调 pytest 并透传退出码）。
- `support.py`：黑盒支撑层（沙箱生命周期、独立网关替身启动、登录/请求助手、期望断言）。回环地址动态构造，
  不写字面量。
- `gateway_stub.py`：独立实现的溪桥网关替身：`/v2/transactions`（API Key 校验、按营业日过滤排序、nextCursor 分页、
  可切换的重复游标）与 `/v2/settlement-files/{date}`（UTF-8 BOM、CRLF、RFC 4180 引号、带符号整数分、X-Statement-Version）。
- `tests/conftest.py`：用例夹具（每例独立 Sandbox；会话级 Chromium）。
- `pytest.ini`、`requirements.txt`：pytest 配置与复核时使用的依赖版本。

## 用例清单（30 个，按公开条款归类）

| 文件 | 用例数 | 覆盖来源 | 用例 |
| --- | --- | --- | --- |
| `tests/test_contract_rbac.py` | 2 | task R3.12；`contracts/openapi.yaml`；`contracts/ui.md` 错误展示 | 健康检查/登录/登录壳与匿名 401；四角色接口权限矩阵（含收银读审计 403、审计只读可写操作 403、角色 403 不越权） |
| `tests/test_ingest.py` | 5 | task R1.1/R1.2/R2.6；`contracts/gateway-api.md`、`contracts/csv-format.md`、`contracts/openapi.yaml`、`contracts/signing.md`、`contracts/env.md` | 分页跟随全部 nextCursor；重复游标有界收敛；按 txnId 幂等且保留过滤条件；UTC+08 营业日与手工台账浮点/字符串金额拒绝；webhook 非整数分金额必须拒绝（复核中曾发现 ref 对数值浮点 100.5 返回 200 并截断为 100，已由交付侧修复，见 `../REPORT.md`） |
| `tests/test_webhook_statements.py` | 6 | task R1.3/R2.4–R2.7；`contracts/signing.md`、`contracts/csv-format.md`、`contracts/openapi.yaml`、`rounds/r2.md` | 验签与 300 秒窗口；eventId 去重跨重启持久；AUTH/SETTLED/REFUND 状态只进不退与退款负向；日结 CSV BOM/CRLF/引号逗号/带符号分/版本；statementVersion 只进不退与同版幂等；四类差异与带符号分 |
| `tests/test_decisions_audit.py` | 4 | task R2.8/R3.10/R3.11；`contracts/openapi.yaml`、`rounds/r3.md` | version 必填、409 携 detail.current、成功 version+1；两会计并发一成一败（不丢失更新、仅一条审计）；重算保留人工决定并写审计（含重算审计与审计过滤）；对账列表过滤与汇总/明细一致 |
| `tests/test_legacy_regression.py` | 3 | task R1.3/R3.4；`rounds/r3.md`（旧手工台账不能丢）；`contracts/openapi.yaml` | 种子形状与 90 条手工台账基线；收银手工台账登记与 422/403 校验；旧数据经同步/日结/重算后不丢 |
| `tests/test_ui.py` | 8 | `contracts/ui.md` 全部章节；`contracts/csv-format.md`；task R2.8/R3.8–R3.12 | 登录/角色显示/导航/退出与错误密码；对账筛选（车场/营业日/差异类型）与明细区字段；确认/核销按钮按角色可见；界面确认落库与版本冲突 role=alert 并刷新；导出差异 CSV（BOM/9 列/全部行/决定列）；收银界面上手工台账并显示、REFUND 筛选与负号；审计只读不可提交、审计日志表格与收银 403 无权限提示；401 回登录区、403 显示无权限 |
| `tests/test_performance.py` | 2 | task R1.1 分页；R2.6/R2.7 重算；`contracts/gateway-api.md`、`contracts/ui.md` | 整月 1200 行/90 车场日每页恰一次请求（180 次）、重复整月在宽松预算内；单车场同步请求数最小化、日结导入一次文件+三车场重算、同版幂等不重算、单项操作在宽松时间预算内 |

上述用例在参考解（ref）黑盒上 30 passed / 0 failed（261.86s，退出码 0）；在初始实现（initial）黑盒上 3 passed / 27 failed（315.05s，退出码 1），仅旧能力基线（健康检查与登录、按 txnId 幂等同步、种子与旧手工台账形状）通过。两组真实运行输出见 `../logs/ref-run.log` 与 `../logs/initial-run.log`，另有参考解自带旧基线 4 passed 的 `../logs/legacy-baseline.log`。复核过程中发现并已闭环的缺陷见 `../REPORT.md` 第 6 节。

## 边界与卫生

- 不含任何本机绝对路径、用户名、终端地址字面量或散列；回环地址在运行时由 `socket.inet_ntop` 动态得到。
- 不读取被测应用的 api 源码、web/src 或 mock_gateway 源码；只运行其公开入口。
- 不调用任何 GitHub/ClawHunt 云端接口；全部流量只在本机回环。
- 运行结束后（`IR_KEEP` 未设置时）自动删除 `IR_RUNS` 工作副本；临时探测脚本不随本目录交付。
