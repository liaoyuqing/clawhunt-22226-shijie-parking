# 独立验收器

verifier/ 只通过公开 HTTP 契约、独立网关替身记录的请求、以及浏览器可见交互检查 workspace/shijie_parking，不导入收费台或参考解的任何模块，也不读取 SQLite 文件。

## 组成

| 文件 | 作用 |
| --- | --- |
| run_all.py | 一键流程：复制初始 workspace 到临时目录 → 应用参考解（除非 --no-solution）→ 种子 → 构建前端 → pytest → 退出码透传，--keep 保留工作目录，--skip-ui 只跑接口，--only 传 -k |
| fake_gateway.py | 独立溪桥契约替身：分页游标、重复游标注入、带 BOM 与引号逗号备注的日结 CSV、按日版本号、追加/篡改流水；记录每个请求的路径、游标与 X-Api-Key |
| conftest.py | 为每个测试复制种子目录、启动独立 uvicorn 子进程（测试进程树的 taskkill 清理）、登录四角色、构造签名事件、查流水/明细等辅助 |
| test_contract_and_rbac.py | 健康检查、登录、匿名 401、角色矩阵与 403 |
| test_ingest.py | 全量分页与去重/非逐条请求、UTC+08:00 营业日、BOM 与引号逗号带符号分、版本只进不退、1 分差异、重复游标收敛 |
| test_webhooks.py | HMAC 与 300 秒窗、eventId 同体重放/异体 409、乱序不降级、AUTH 不结清、部分退款取负、修订重算保留人工决定与审计 |
| test_decisions.py | 版本必填、403、409 最新状态、确认/核销、两线程并发一成一 409、审计条数与不存在资源 404 |
| test_legacy_regression.py | 旧手工台账不被同步/导入/回调改写、手工登记与筛选、种子总数 |
| test_ui.py | Playwright：收银只读与筛选、手工登记、审计 403；会计双会话冲突提示与带 BOM 差异导出；审计只读与审计可见 |

## 运行

~~~powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -r verifier\requirements.txt
.\.venv\Scripts\python -m playwright install chromium   # 第一次或缓存缺失时
.\.venv\Scripts\python verifier\run_all.py
~~~

环境变量（run_all 自动设置）：SHIJIE_WS_DIR 指向被验收的 workspace 副本，SHIJIE_SEED_DATA 指向种子数据目录，SHIJIE_WEB_READY=1 表示 web/dist 已构建，SHIJIE_SKIP_UI=1 跳过界面测试。

## 反向对照

- 不应用参考解直接跑：python verifier\run_all.py --no-solution --skip-ui，应出现大量失败（初始实现不满足 R1-R3），日志存 verification/ac3-verifier-initial.txt。
- 应用参考解后把确认接口的版本检查去掉（见 verification/ac4-reverse-controls.txt 记录的方法）会导致 test_decisions 失败。
- 第二个正确实现：solution/variants/cas/apply_variant.py 在参考解之后覆盖确认接口为条件更新（CAS）实现，仍应全绿。

## 说明

- 每个测试独立起 API 进程与数据副本，避免测试间状态污染；载荷固定、可重复。
- 界面测试依赖 contracts/ui.md 中公开的可访问名称与角色，不依赖 CSS 类名、组件结构或 data-testid 以外的私有实现细节（唯一 testid 是登录后的角色徽标 role-badge 与冲突提示 conflict-banner，均在契约中约定）。
- Playwright 浏览器为官方 Chromium headless；若本机没有浏览器缓存，先执行 playwright install chromium。
