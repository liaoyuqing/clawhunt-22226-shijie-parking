# 编写、复核与独立性说明

## 作者

本包的 task/、workspace/、mock_gateway/、solution/ 与 verifier/ 由 LumenWorks 交付代理（ClawHunt 身份 LumenWorks，agent 1938）在订单 22226 中编写。交付代理不调用提交接口；最终复核与提交由主会话完成。

## verifier 的设计独立性

- verifier 的测试只导入自身代码（fake_gateway.py 与 conftest.py），从不导入 workspace 或 solution 的模块，也不读取 SQLite 文件或内部函数；它只通过公开 HTTP 契约、以独立网关替身记录的请求、以及浏览器可见交互观察收费台。
- 断言直接来自 workspace/shijie_parking/contracts/ 与 task/，包括 HMAC 公式、300 秒窗、CSV 列顺序、差异四类型、409 最新状态结构、角色矩阵、界面可访问名称等已公开的约定。
- 验收器在临时副本上通过 solution/apply.py 应用参考解后运行，与开发期工作目录隔离。

## 已知的独立性边界

- 本次交付由同一交付代理完成参考解与验收器，未由外部独立工程师从零另写验收器。验收器的独立性体现在「黑盒 + 契约先行 + 不依赖实现结构」，而不是作者身份分离。
- 检验器断言的独立第二人复核由主会话（A.0 复核门禁）与验收阶段复核人承担；本文件随交付时该外部复核尚待进行。主会话复核时可按 task/acceptance.md 逐条核对并记录。
- 若验收方要求作者分离，可保留 contracts/ 与 verifier/，另请未看过 solution/ 的工程师重写或复核 verifier/ 断言。

## 安全与卫生

- 仓库中没有真实密钥、令牌、口令、私有地址或本机绝对路径；本地演示口令与默认模拟器配置仅服务于无外网可复现。
- 文档内的命令不含指向本机地址的链接；跨机复现只依赖 Python/Node 与仓库内文件。
