# 运行环境与进程契约

## 工具链

- Python 3.12（标准库 sqlite3 随附）
- Node 22 LTS（仅前端构建与开发服务器）
- 无外部数据库、无外网支付账号、无真实密钥

## 进程入口

| 进程 | 启动命令（在 shijie_parking 目录下） | 说明 |
| --- | --- | --- |
| 种子 | PYTHONPATH=api python -m app.seed | 重建 SQLite 与网关数据文件，可重复执行 |
| API | PYTHONPATH=api python -m uvicorn app.main:app --host :: --port <port> | 同时托管 web/dist（若已构建） |
| 模拟网关 | python -m uvicorn server:app --app-dir mock_gateway --host :: --port <port> | 读 SHIJIE_DATA_DIR 下的 gateway_transactions.json |
| 前端开发 | npm run dev（web 目录） | 代理 /api 到 SHIJIE_API_ORIGIN |

## 环境变量

| 变量 | 默认 | 用途 |
| --- | --- | --- |
| SHIJIE_DATA_DIR | shijie_parking/runtime | shijie.db 与 gateway_transactions.json 所在目录 |
| SHIJIE_GATEWAY_BASE_URL | 程序内默认：本机 IPv6 回环地址的 8010 端口 | 收费台调用网关的基地址 |
| SHIJIE_GATEWAY_API_KEY | xiqiao-local-key | 网关 X-Api-Key |
| SHIJIE_WEBHOOK_SECRET | xiqiao-local-webhook-secret | 回调 HMAC 密钥 |
| SHIJIE_API_ORIGIN | 无 | Vite 开发代理目标 |
| GATEWAY_PAGE_SIZE | 7 | 模拟网关每页条数 |
| GATEWAY_CONTROL | 未使用 | 控制口默认开放，仅限本地开发 |

## 种子输出约定

执行 app.seed 后：

- SHIJIE_DATA_DIR/shijie.db 含 3 个车场、4 个账号、90 条旧手工台账、1,200 条合成流水；
- SHIJIE_DATA_DIR/gateway_transactions.json 含同样 1,200 条网关流水（确定性、按 occurredAt+txnId 排序）；
- 两次重置得到相同车场与流水内容（数据库文件字节不要求一致）。

## 验收进程约定

独立 verifier 不导入收费台实现代码，只通过上述环境变量启动种子、API 与自带的网关替身，
通过公开 HTTP 契约与浏览器可见交互观察结果。
