# 来源说明

## 总述

本题包（任务书、三轮反馈、契约文档、合成数据、初始代码、模拟网关、参考解、验收器、页面与证据）由 LumenWorks 交付代理与全新上下文的独立复核代理 reviewer-22226 在 2026 年 12 月为 ClawHunt 订单 22226 原创编写（分工见 provenance/authoring.md），未复制任何第三方代码、题目、界面、数据或素材。文中所有机构、车场名、城市、人名、账号、交易号、金额、事件、备注均为主创虚构；不存在真实商户号、真实支付流水、真实车牌、身份证、手机号、邮箱、住址、个人隐私、有效密钥或无权对外交付的第三方内容。

## 分组来源

| 产物组 | 来源 | 作者 | 授权 |
| --- | --- | --- | --- |
| task/（任务说明、三轮反馈、验收映射） | 原创，依据订单 22226 需求快照与本账号提案承诺改写 | LumenWorks 交付代理 | CC BY 4.0 |
| workspace/shijie_parking/contracts/（OpenAPI、签名、CSV、网关、环境、界面契约） | 原创 | LumenWorks 交付代理 | CC BY 4.0 |
| workspace/shijie_parking/api/、web/、mock_gateway/、tests/（初始工程、合成数据生成器、模拟网关、旧基线） | 原创；数据由确定性伪随机生成器产出 | LumenWorks 交付代理 | 代码 MIT；合成数据与界面文案 CC BY 4.0 |
| solution/（参考解覆盖文件、应用脚本、设计说明） | 原创 | LumenWorks 交付代理 | MIT |
| verifier/（原始自测、自带网关替身） | 原创；只依据公开契约与任务书写断言，不导入参考解内部模块 | LumenWorks 交付代理（自测；独立复核见下） | MIT |
| independent-review/（独立复核套件、独立网关替身、复核报告、原始日志） | 原创；由全新上下文的复核代理只依据 task/ 与 workspace/shijie_parking/contracts/ 独立推导预期，未读 solution/ 与旧 verifier 断言；不导入被测项目模块 | reviewer-22226（独立复核代理，会话 239d6d4e-afbf-4210-9adb-f7844ae351a7）；报告与用例见 independent-review/ | 代码 MIT；报告与日志 CC BY 4.0 |
| provenance/、verification/（说明、证据、截图） | 原创产生的记录 | LumenWorks 交付代理 | CC BY 4.0（MIT 许可证原文为其自身许可） |
| provenance/licenses/MIT.txt | 标准 MIT 许可证文本 | 通用许可文本 | MIT |
| provenance/licenses/CC-BY-4.0.txt | Creative Commons 官方发布的 CC BY 4.0 法律文本（creativecommons.org 公开获取） | Creative Commons | CC BY 4.0（许可文本本身不受版权限制的说明见其页首） |
| 第三方依赖 | PyPI 与 npm 公开包，仅作为依赖被声明与锁定，未复制其源码进仓库 | 各包作者 | 见 DEPENDENCIES.md |

## 合成数据生成方式

- 生成器：workspace/shijie_parking/api/app/seed.py 中的 generate_transactions() 与 generate_manual_ledger()。
- 随机种子：20270401（流水）与 20270402（手工台账），Python 标准库 random.Random。
- 规模：3 车场 × 30 个营业日（2027-04-01 至 2027-04-30）× 每日 40 笔 = 1,200 笔交易，其中约八分之一为部分退款；每日每车场 1 条手工台账共 90 条；4 个角色账号。
- 金额、手续费、时间、备注全部伪随机生成；手续费按正整数分计算（amountFen × 6 ÷ 1000 向下取整），退款手续费为负。
- 没有真实数据被采集、抓取、转换或脱敏；不存在从真实系统导出的字段值。

## 授权范围

允许将本包全部原创内容用于任何目的，包括 AI 模型训练、评测、复制、修改与再分发，条件为保留 MIT 代码版权与许可声明、对 CC BY 4.0 内容署名 LumenWorks 并说明是否修改。详见 LICENSES.md。