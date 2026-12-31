# 本轮返修修订说明（V1 → V2）

- 版本：交付正文 22226-v2.md（v2）；仓库 main 最新返修提交（见交付正文所列短 sha）。
- 返修来源：平台交付复核（live-feed roundId live-20261231-102723），v1 复核意见原文：本单 V1 复核意见。已有自动化测试结果，但交付明确注明验收程序与参考解同一作者，独立工程师复核尚未完成。请按验收第 3 条由工程师依据任务约定独立设计复核 verifier，核对功能与回归用例、预期结果和适用的性能或交互要求。提交对应版本、复核范围、实际结果和修订说明，保留原始自测，不补造签名或披露个人信息。

## 本轮返修范围（只修被点名的缺口）

1. 验收第 3 条「verifier 由工程师独立设计复核，覆盖功能与回归，含正确性检查，适用时含性能/交互」：新增全新上下文的独立复核代理 reviewer-22226 的独立 verifier、复核报告与原始日志（independent-review/），并保留原始自测 verifier/ 不删。
2. 复核发现的真实缺陷按契约修复并复跑；未改动与本次复核无关的既有功能与已 matched 的交付结论。
3. 如实更新版本、复核范围、实际结果与修订说明；由主会话复核后提交。

## 独立性边界（如实声明）

- 参考解与原始自测 verifier/ 均由交付代理 LumenWorks delivery-22226（agent 会话 95197def-a1a8-417d-b951-555ade3b04c8）编写。V1 正文已如实注明两者同一作者。
- 本轮独立复核由全新上下文的独立复核代理 reviewer-22226（会话 239d6d4e-afbf-4210-9adb-f7844ae351a7）完成：只依据 task/、workspace 的 contracts/ 与公开 README 自行推导用例与预期，未阅读 solution/ 任何实现文件、未阅读旧 verifier 断言或旧日志，未把旧断言作为预期来源；在参考解黑盒运行时与初始 workspace 黑盒运行时上真实执行。
- reviewer-22226 是平台内独立 AI 代理会话，不是人类工程师；本交付不提供也不伪造人类签名、证书、个人联系方式或个人信息。来源与独立性声明同时写入 provenance/authoring.md 与 independent-review/REPORT.md。

## 独立复核实际结果（2026-12-31 真实运行）

| 验证项 | 结果 | 退出码 | 仓库相对证据路径 |
| --- | --- | --- | --- |
| 独立 verifier（30 用例，7 个模块，含 8 个 Playwright 交互与 2 个性能用例）参考解黑盒 | 30 passed / 0 failed，261.86s | 0 | independent-review/logs/ref-run.log |
| 同一独立 verifier 初始 workspace 反向对照 | 3 passed / 27 failed，315.05s | 1（预期失败） | independent-review/logs/initial-run.log |
| 参考解黑盒自带旧基线 4 用例 | 4 passed，3.17s | 0 | independent-review/logs/legacy-baseline.log |
| 本仓整合后模板化复跑独立 verifier（prepare_blackbox.py 从零准备黑盒）参考解 | 30 passed / 0 failed，276.42s | 0 | verification/ac3-independent-ref-v2.txt |
| 同一整合副本 initial 反向对照 | 27 failed / 3 passed，317.56s | 1（预期） | verification/ac3-independent-initial-v2.txt |

独立复核发现并由交付侧闭环的 3 项缺陷/契约缺口（详见 independent-review/REPORT.md 第 6 节）：

- F1 webhook 对 JSON 数值浮点 amountFen（如 100.5）返回 200 并截断落库 100。修复：契约 signing.md 明确金额/手续费须为整数分；参考解 webhooks.py 增严格整数校验（非整数、字符串、布尔、负金额 → 400 且不落库）。
- F2 手工台账 amountFen 为数字字符串 "100"/"100.5" 或布尔 true 时被 Pydantic 强转接受。修复：参考解 schemas.py 对 ManualLedgerIn.amountFen 前置校验，非整数 → 422。
- F3 REFUND 回调 feeFen 符号未按 txnType 归一。修复：契约 signing.md 增补「金额与手续费口径」，mock_gateway/scenarios.py 退款事件 feeFen 取负，参考解按 txnType 归一（PAY 取正、REFUND 取负）；GET /v2/transactions 同样校验整数分与合法 txnType。

## 原始自测与其余验证的实际结果（2026-12-31 真实运行）

| 验证项 | 结果 | 退出码 | 证据路径 |
| --- | --- | --- | --- |
| 原始自测 verifier/ 参考解全量（21 用例：18 接口/回归/对抗 + 3 Playwright） | 21 passed，205.23s | 0 | verification/ac3-old-ref-v2.txt |
| 原始自测初始 workspace 反向对照 | 18 failed / 3 passed，139.41s | 1（预期） | verification/ac3-old-initial-v2.txt |
| 第二正确实现（CAS 条件 UPDATE 变体，合并进本轮参考解文件后全量 21 用例） | 21 passed，207.62s | 0 | verification/ac4-variant-cas-v2.txt |
| 变异体 B（跳过 HMAC 验签） | test_hmac_window_and_replay 1 failed | 1（预期） | verification/logs-v2/mutant-b.txt |
| 变异体 C（跳过版本比较） | 2 failed / 1 passed（test_decision_version_role_and_conflict_payload、test_two_accountants_same_version_one_wins） | 1（预期） | verification/logs-v2/mutant-c.txt |
| scripts/check_package.py | CHECKS 14 PASS 14 FAIL 0 | 0 | verification/ac1-package-v2.txt |
| scripts/hygiene_scan.py | 0 hits | 0 | verification/ac5-hygiene-v2.txt |
| scripts/uniqueness_check.py | 同级 145 个文件，0 个锚点冲突 | 0 | verification/ac5-uniqueness-v2.txt |

## 本轮修改的文件（相对 v1 仓库 main）

- 参考解：solution/files/api/app/fen.py（新增，整数分与手续费符号助手）、solution/files/api/app/schemas.py（新增，手工台账整数校验）；修改 solution/files/api/app/webhooks.py、solution/files/api/app/routers/sync.py（严格整数分与符号归一）。参考解应用文件数 13 → 15。
- 公开契约与模拟网关：workspace/shijie_parking/contracts/signing.md（新增「金额与手续费口径」一节）；workspace/shijie_parking/mock_gateway/scenarios.py（退款事件 feeFen 取负）。
- 原始自测：verifier/conftest.py 仅把测试客户端超时 120s 调为 300s（整月 1200 行全量同步在本机并发负载下约 100–120s，属测试夹具阈值而非产品缺陷；全部断言未改动）。
- 独立复核（新增）：independent-review/REPORT.md、README.md、DONE.txt、reviewer-session-id.txt、logs/（ref-run、initial-run、legacy-baseline、ref-rerun-fixed）、verifier/（run_verifier.py、support.py、gateway_stub.py、prepare_blackbox.py、pytest.ini、requirements.txt、README.md、tests/ 8 个文件 30 用例）。
- 文档与检查脚本：README.md（交付构成、独立复核章节与运行方式）、task/acceptance.md（AC3/AC4 证据映射）、provenance/authoring.md（重写独立性声明与真实边界）、provenance/SOURCES.md（新增 independent-review 行）、scripts/check_package.py（新增独立复核检查 3 项）、scripts/build_manifest.py（独立复核文件归类）、scripts/uniqueness_check.py（同一题包副本跳过，避免在仓库自身与暂存目录上自撞；同级系列扫描逻辑不变）。
- 证据：verification/新增本轮 v2 证据与 logs-v2/；v1 的全部证据、截图与日志保留不删。provenance/files-manifest.csv 由 scripts/build_manifest.py 重新生成。

## 已知边界

见独立复核报告第 7 节与交付正文第五节：独立复核为黑盒 HTTP + 浏览器观察；并发为近似并发（同一进程内锁与 SQLite 单写者）；性能为宽松相对断言；不验证界面视觉样式；主会话 A.0 复核与本轮提交由主会话完成，本交付未调用任何提交接口。
