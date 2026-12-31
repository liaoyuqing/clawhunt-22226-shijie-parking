# 验收标准与证据映射

## 平台原始验收标准

1. 一道完整的「FastAPI + React·接口联调」题：任务说明、初始 workspace、参考解、verifier 齐全。
2. 环境能独立启动并稳定复现。
3. verifier 由工程师独立设计复核，覆盖功能与回归，含正确性检查，适用时含性能/交互。
4. 不完整实现与规避测试不通过；不同正确实现均通过。
5. 附来源与授权说明。

## 本题包如何满足

| AC | 产物 | 验证与证据 |
| --- | --- | --- |
| AC1 完整题包 | task/（任务说明 + 三轮反馈 + 本文件）、workspace/shijie_parking/（初始 workspace）、solution/（参考解 + 补丁脚本 + 设计 + 第二正确实现变体）、verifier/（原始自测黑盒验收器）、independent-review/（独立复核套件与报告） | scripts/check_package.py 逐项存在性/契约非空/种子计数检查（v2 新增独立复核 3 项）；verification/ac1-package.txt、verification/ac1-package-v2.txt |
| AC2 可独立启动复现 | workspace 自带 SQLite、模拟网关与锁定依赖；seed 确定性生成 3 车场、1,200 流水 | 干净目录复跑安装、seed 两次、旧基线测试、前端构建、全量 verifier；verification/ac2-clean-run.txt、verification/logs/ |
| AC3 独立复核的 verifier | verifier/ 原自测（21 用例）+ independent-review/ 独立复核套件（全新上下文复核代理 reviewer-22226 仅依据 task/ 与 contracts/ 独立设计，未读 solution/ 与旧 verifier 断言）；两者均仅经 HTTP、持久结果与浏览器交互观察；覆盖功能、回归、正确性、对抗、公平性、交互与适用性能 | verification/ac3-verifier-solution.txt、verification/ac3-verifier-initial.txt、verification/ac3-old-ref-v2.txt、verification/ac3-old-initial-v2.txt、verification/ac3-independent-ref-v2.txt、verification/ac3-independent-initial-v2.txt、independent-review/REPORT.md、independent-review/README.md、provenance/authoring.md |
| AC4 反向对照与多实现 | 初始 workspace 与故意削弱的实现应失败；第二个正确实现（CAS 版确认）应全部通过 | verification/ac4-reverse-controls.txt、verification/ac4-variant-cas.txt、verification/ac3-verifier-initial.txt、verification/ac4-variant-cas-v2.txt、verification/ac3-old-initial-v2.txt、independent-review/logs/initial-run.log |
| AC5 来源与授权 | provenance/SOURCES.md、LICENSES.md、DEPENDENCIES.md、synthetic-data.md、licenses/、files-manifest.csv | verification/ac5-uniqueness.txt、scripts/uniqueness_check.py、scripts/hygiene_scan.py |

## verifier 测试与 AC 对应

| 文件 | 关注点 |
| --- | --- |
| test_contract_and_rbac.py | 登录、401/403、四角色写读权限矩阵 |
| test_ingest.py | 全量分页、重复游标有界收敛、UTC+08:00 营业日、BOM/引号逗号带符号分 CSV、版本只进不退、1 分容差为零的金额核对 |
| test_webhooks.py | HMAC 与 300 秒窗、eventId 去重与异体 409、乱序状态只进不退、AUTH 不计结清、退款取负、修订重算保留人工决定与审计 |
| test_decisions.py | 版本必填与冲突 409 最新状态、人工确认/核销、并发一成一 409、审计条数 |
| test_legacy_regression.py | 旧现金/月卡台账、手工登记、筛选、种子计数 |
| test_ui.py | 收银只读筛选与旧功能、会计并发冲突提示与导出、审计只读与审计日志 |