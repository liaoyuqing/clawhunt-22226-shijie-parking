# 独立复核（reviewer-22226 · 订单 22226）

本目录是 ClawHunt 订单 22226 题包的**独立复核产物**：在不阅读参考解源码、不参考旧 verifier 断言的前提下，仅依据任务书与公开契约自行推导并编写一套独立黑盒 verifier，并在两份黑盒运行时（参考解 ref、初始 workspace initial）上真实执行。对应验收第 3 条「verifier 由工程师独立设计复核，覆盖功能与回归，含正确性检查，适用时含性能/交互」。

## 目录内容

| 路径 | 说明 |
| --- | --- |
| `REPORT.md` | 独立复核报告（范围、依据与独立性声明、30 用例×预期×实际、命令与日志、发现与处理、限制、结论、署名与会话 id） |
| `verifier/` | 独立黑盒 verifier：pytest + httpx + Playwright，自带独立网关替身与 runner；运行方式见 `verifier/README.md` |
| `logs/ref-run.log` | 参考解黑盒全量原始输出：30 passed / 0 failed，261.86s，退出码 0 |
| `logs/initial-run.log` | 初始 workspace 黑盒全量原始输出：3 passed / 27 failed，315.05s，退出码 1 |
| `logs/legacy-baseline.log` | 参考解黑盒自带旧基线 4 个测试：4 passed，3.17s，退出码 0 |
| `logs/ref-rerun-fixed.log` | 过程中一次 `test_ingest.py` 调试重跑（历史中间态：2 failed / 4 passed，退出码 1） |
| `reviewer-session-id.txt` | 复核会话 id（239d6d4e-afbf-4210-9adb-f7844ae351a7） |
| `DONE.txt` | 完成摘要（用例数、ref/initial 结果、发现、产出路径） |

`inputs/`（任务书与公开契约副本）、`blackbox/`（黑盒运行时副本）与 `BRIEF.md`（复核交底）为复核工作输入，不属于交付物，发布时排除。

## 快速运行

需要 Python 3.12 与 `verifier/requirements.txt` 中的依赖（已执行 `playwright install chromium`），以及两份黑盒副本位于 `independent-review/blackbox/{ref,initial}/shijie_parking`：

```
<IR_PYTHON> independent-review/verifier/run_verifier.py --target ref
<IR_PYTHON> independent-review/verifier/run_verifier.py --target initial
```

更多参数与环境变量见 `verifier/README.md`。

## 结果摘要

- 参考解（ref）黑盒：**30 passed / 0 failed**，退出码 0。
- 初始 workspace（initial）黑盒：**3 passed / 27 failed**，退出码 1；通过的 3 条均为旧能力基线（健康检查与登录、按 txnId 幂等同步、种子与旧手工台账形状），其余新需求全部反向暴露。
- 复核中发现并已由交付侧闭环 3 项真实缺陷/契约缺口：webhook 接受 JSON 数值浮点 amountFen 并截断（已修为 400/422）、手工台账数字字符串/布尔金额被强转接受（已修为 422）、REFUND 回调 feeFen 符号未归一（`contracts/signing.md` 增补金额与手续费口径，网关夹具与参考解同步修正）。详见 `REPORT.md` 第 6 节。

## 边界

只通过公开 HTTP 路由、HMAC 签名 webhook、独立实现的网关替身与浏览器可见交互观察被测实现；未读取任何 `solution/` 实现文件、旧 `verifier/` 断言或黑盒副本的实现源码；不调用任何云端接口，全部流量在本机回环；测试数据全部为合成数据，未使用真实凭据、证书或个人信息。

独立复核代理 reviewer-22226 + 会话 id 239d6d4e-afbf-4210-9adb-f7844ae351a7 · 2026-12-31
