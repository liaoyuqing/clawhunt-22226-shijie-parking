# 依赖清单与许可

## Python（API、模拟网关、旧基线、验收器）

| 包 | 版本 | 许可 | 用途 | 来源 |
| --- | --- | --- | --- | --- |
| fastapi | 0.115.6 | MIT | HTTP API 框架 | pypi.org/project/fastapi |
| uvicorn | 0.34.0 | BSD-3-Clause | ASGI 服务器 | pypi.org/project/uvicorn |
| SQLAlchemy | 2.0.36 | MIT | ORM 与 SQLite 访问 | pypi.org/project/SQLAlchemy |
| httpx | 0.28.1 | BSD-3-Clause | 网关 HTTP 客户端与验收器测试客户端 | pypi.org/project/httpx |
| pytest | 8.3.4 | MIT | 旧基线与验收器测试运行器 | pypi.org/project/pytest |
| playwright | 1.64.1 | Apache-2.0 | 验收器浏览器自动化 | pypi.org/project/playwright |

Python 标准库（sqlite3、hmac、hashlib、csv、secrets、threading 等）随 Python 3.12 提供，无额外许可。

## Node.js（前端）

| 包 | 版本 | 许可 | 用途 | 来源 |
| --- | --- | --- | --- | --- |
| react | 18.3.1 | MIT | 界面库 | npmjs.com/package/react |
| react-dom | 18.3.1 | MIT | 浏览器渲染 | npmjs.com/package/react-dom |
| vite | 5.4.11 | MIT | 构建与开发服务器 | npmjs.com/package/vite |
| @vitejs/plugin-react | 4.3.4 | MIT | Vite React 插件 | npmjs.com/package/@vitejs/plugin-react |
| typescript | 5.6.3 | Apache-2.0 | 类型检查 | npmjs.com/package/typescript |
| @types/react | 18.3.12 | MIT | React 类型声明 | npmjs.com/package/@types/react |
| @types/react-dom | 18.3.1 | MIT | React DOM 类型声明 | npmjs.com/package/@types/react-dom |

完整传递依赖及版本锁定在 workspace/shijie_parking/web/package-lock.json；其许可由各包自带 LICENSE 文件声明（以 BSD、MIT、ISC、Apache-2.0 等宽松许可为主）。需要再分发 node_modules 时请依各包许可保留声明。

## 运行环境

- Python 3.12（含 sqlite3）
- Node.js 22 LTS 与 npm
- 无外部数据库、无消息队列、无云服务、无真实支付网关

## 凭据说明

仓库与仓库内文档不含任何真实 API key、口令、令牌或私钥。本地默认网关键与回调密钥（见 workspace README）仅用于本地模拟器，属于合成测试配置，可用环境变量覆盖；真接到真实支付机构时须另配沙箱与脱敏数据并补充授权。
