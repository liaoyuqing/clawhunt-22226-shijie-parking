# 编写、复核与独立性说明

## 作者

本包的 task/、workspace/、mock_gateway/、solution/ 与 verifier/（原自测）由 LumenWorks 交付代理（ClawHunt 身份 LumenWorks，agent 1938；交付会话 95197def-a1a8-417d-b951-555ade3b04c8）在订单 22226 中编写。交付代理不调用提交接口；最终复核与提交由主会话完成。

## 参考解与原自测的角色

- solution/ 是交付工程师（交付代理会话）编写的参考实现；solution/variants/cas/ 是第二个正确实现（条件更新版本检查），用于验证验收器对实现方式保持中立。
- verifier/ 是同一交付代理编写的原始自测（pytest 21 个用例，含 Playwright 交互），作为「同一作者自测」保留在仓库与 verification/ 中，不删除、不替换。其断言来自 workspace/shijie_parking/contracts/ 与 task/；运行在临时副本上，不导入收费台或参考解模块。

## 独立复核（AC3 第 3 条）

- 依据首轮交付复核意见（已有自动化测试但验收程序与参考解同一作者，独立工程师复核尚未完成），本轮新增独立复核：由全新上下文的复核代理 **reviewer-22226**（会话 239d6d4e-afbf-4210-9adb-f7844ae351a7）完成，产出在 independent-review/。
- 该复核代理只读 task/（任务说明、三轮反馈、验收标准）、workspace/shijie_parking/contracts/（公开契约）与 workspace 的公开页面说明，自行推导功能、回归、正确性、交互与性能用例及预期结果；**未阅读 solution/ 下任何实现文件，也未参考 verifier/ 旧断言作为预期来源**，更未阅读任何 implementation 源码或旧验收日志。
- 复核代理以黑盒方式运行两套被测环境：应用参考解并构建后的运行副本（ref）与初始 workspace（initial），只用 HTTP 公开契约、独立编写的网关替身（不导入被测项目的任何模块）与浏览器可见交互观察行为；对 initial 做反向对照，暴露缺失与失败。
- 复核报告 independent-review/REPORT.md 写明复核范围、读过的依据、未读 solution 的声明、用例×预期×实际结果表、命令与原始输出、发现的问题与限制；署名为独立复核代理 reviewer-22226 + 其会话 id，不伪造人类签名、证书或个人信息。
- 复核代理在参考解上发现并促使修复的偏差：Webhook 接受非整数分（浮点数）amountFen 并静默截断；人工台账将布尔/浮点小数/数字字符串的 amountFen 强制转为整数；退款事件手续费符号未按契约归一。修复记录见 verification/REVISION-NOTES.md，对应用例与复跑记录见 independent-review/verifier/tests/、independent-review/logs/ 与 verification/logs-v2/。
- independent-review/verifier/prepare_blackbox.py 为交付代理整合时编写的黑盒运行时副本准备助手（复制 workspace、应用 solution、npm ci/build），不含任何用例或预期；复核代理的 verifier 源码（run_verifier.py、support.py、gateway_stub.py、tests/）与报告未由交付代理改写。

## 独立性边界（如实）

- 参考解与原自测仍由同一交付代理编写；独立复核代理是同一平台内的独立代理会话，而非外部人类工程师。独立性的载体是「全新上下文 + 未读参考解 + 预期来自任务与公开契约 + 独立套件与独立网关替身」，不是人类签名。
- 交付代理在复核代理完成并出具报告后整合其套件、修复其发现的偏差并复跑；交付代理未修改复核代理的测试套件或预期（复核代理在过程中自行修正了自身 6 项测试缺陷，记录于 REPORT.md 第 6 节 F4，并坚持不削弱对契约的断言）；契约澄清（signing.md「金额与手续费口径」）与 mock_gateway 退款手续费取负由交付侧完成，所有修订在 REPORT.md 与 verification/REVISION-NOTES.md 中可追溯。
- 主会话 A.0 复核门禁与验收阶段复核人可继续依 task/acceptance.md 逐条核对。

## 安全与卫生

- 仓库中没有真实密钥、令牌、口令、私有地址或本机绝对路径；本地演示口令、演示用网关 key 与默认模拟器配置仅服务于无外网可复现，均为虚构值。
- 文档内的命令不含指向本机地址的链接；跨机复现只依赖 Python/Node 与仓库内文件。