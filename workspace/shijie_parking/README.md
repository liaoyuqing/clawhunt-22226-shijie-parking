# 石阶停车收费台（初始 workspace）

石阶停车三处车场 2027 年 4 月的旧日结台：已有现金/月卡手工台账、角色登录与「溪桥支付」模拟网关；联调部分只写了半套，需要按 contracts/ 补齐并修正。

## 目录

| 路径 | 说明 |
| --- | --- |
| api/ | FastAPI + SQLAlchemy + SQLite 服务；5 个业务模块、SQL 迁移、确定性种子 |
| web/ | React + Vite 旧日结台 |
| mock_gateway/ | 本地溪桥契约模拟器（重复游标、过期签名事件、重推乱序、旧版 CSV、并发场景脚本） |
| contracts/ | OpenAPI、签名头、CSV 规范、模拟网关契约、环境变量、界面契约 |
| tests/ | 旧基线测试（现金/月卡台账、登录、健康检查） |

## 环境

- Python 3.12（SQLite 随标准库提供）
- Node 22 LTS（前端构建）
- 不需要外网、真实账号或真实支付密钥；网关密钥与回调密钥均为本地模拟器默认值，可用环境变量覆盖。

## 安装与启动

在 workspace/shijie_parking 目录下：

~~~powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -r api\requirements.txt
.\.venv\Scripts\python -m pip install -r mock_gateway\requirements.txt
$env:PYTHONPATH = "api"
.\.venv\Scripts\python -m app.seed
~~~

seed 输出一份 JSON 摘要：3 个车场、1,200 条合成缴费/退款、90 条手工台账、4 个角色账号；同时写入合成网关数据文件 runtime/gateway_transactions.json。重复执行得到相同的车场与流水（确定性种子）。

开三个终端（都先设置 PYTHONPATH=api；端口用参数指定）：

~~~powershell
# 终端 1：模拟网关（默认监听全部 IPv6 接口的 8010 端口）
.\.venv\Scripts\python -m uvicorn mock_gateway.server:app --app-dir mock_gateway --host :: --port 8010

# 终端 2：收费台 API（默认监听 8000 端口）
$env:PYTHONPATH = "api"
.\.venv\Scripts\python -m uvicorn app.main:app --host :: --port 8000

# 终端 3：前端开发服务器（需要先设置 SHIJIE_API_ORIGIN 指向 API 源）
cd web
npm ci
npm run dev
~~~

前端开发服务器把 /api 代理到 SHIJIE_API_ORIGIN；生产构建（npm run build）后由 API 直接托管 web/dist，同源访问，无需代理。

角色账号（合成，供本地演示）：

| 用户名 | 密码 | 角色 |
| --- | --- | --- |
| shouyin_lin | Cashier#2027 | cashier（收银） |
| kuaiji_zhou | Accountant#2027 | accountant（会计） |
| shenji_qin | Auditor#2027 | auditor（审计） |
| guanli_chen | Admin#2027 | admin（管理员） |

## 旧基线测试

~~~powershell
$env:PYTHONPATH = "api"
.\.venv\Scripts\python -m pytest tests -q
~~~

旧基线只覆盖登录、健康检查、现金/月卡手工台账；联调缺陷由 verifier 检查。

## 模拟网关注入场景

- 重复游标：POST /__control/cursor 设置 repeatCursor 次数；GET /__control/requests 查看请求记录。
- 旧版/修订日结：POST /__control/statement-version 设置某日 statementVersion；POST /__control/transactions 追加或覆盖网关流水。
- 过期签名、重推乱序、并发确认：mock_gateway/scenarios.py（用法见 --help）。

## 运行时配置（环境变量）

| 变量 | 默认 | 用途 |
| --- | --- | --- |
| SHIJIE_DATA_DIR | shijie_parking/runtime | SQLite 与网关数据文件目录 |
| SHIJIE_GATEWAY_BASE_URL | 程序内默认：本机 IPv6 回环地址的 8010 端口 | 溪桥模拟网关地址 |
| SHIJIE_GATEWAY_API_KEY | xiqiao-local-key | 网关请求头 X-Api-Key |
| SHIJIE_WEBHOOK_SECRET | xiqiao-local-webhook-secret | 回调 HMAC 密钥 |
| SHIJIE_API_ORIGIN | 无 | Vite 开发代理目标 |
| GATEWAY_PAGE_SIZE | 7 | 模拟网关每页条数 |
