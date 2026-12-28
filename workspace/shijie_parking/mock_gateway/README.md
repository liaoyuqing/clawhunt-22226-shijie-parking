# 溪桥支付本地契约模拟器

FastAPI 小服务，读取 SHIJIE_DATA_DIR/gateway_transactions.json（由 app.seed 生成），实现：

- GET /v2/transactions?lotCode=&businessDate=&cursor=（X-Api-Key 校验、按营业日 UTC+08:00 过滤、nextCursor 分页）
- GET /v2/settlement-files/{businessDate}（UTF-8 BOM CSV，11 列，带符号分，statementVersion，引号与逗号按 RFC 4180）
- /__control/*：reset、cursor（重复游标次数）、page-size、statement-version、transactions（追加/覆盖）、transactions/delete、requests（查看请求记录）

启动（在 shijie_parking 目录）：

~~~powershell
.\.venv\Scripts\python -m uvicorn server:app --app-dir mock_gateway --host :: --port 8010
~~~

默认密钥 xiqiao-local-key、默认分页 7 条，可由 SHIJIE_GATEWAY_API_KEY / GATEWAY_PAGE_SIZE 覆盖。

scenarios.py 提供签名回调与并发确认演练：

先在当前 shell 设置 SHIJIE_API_ORIGIN 为启动 API 时使用的访问源（含端口），再执行：

~~~powershell
.\.venv\Scripts\python mock_gateway\scenarios.py webhook --base-url $env:SHIJIE_API_ORIGIN --scenario out_of_order
.\.venv\Scripts\python mock_gateway\scenarios.py webhook --base-url $env:SHIJIE_API_ORIGIN --scenario expired
.\.venv\Scripts\python mock_gateway\scenarios.py race --base-url $env:SHIJIE_API_ORIGIN --token $env:SHIJIE_TOKEN --diff-key $env:SHIJIE_DIFF_KEY --version $env:SHIJIE_VERSION
~~~

仅用于本地开发与教学演示；验收器使用自带替身，不依赖本模拟器。
