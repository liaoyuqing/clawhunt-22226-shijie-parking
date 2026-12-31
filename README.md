# 石阶停车｜支付流水与日结对账接口联调（FastAPI + React，困难）

本题包面向「接口联调」真实开发场景：为虚构的「石阶停车」收费台接入虚构的「溪桥支付」交易查询、日结回调与日结对账文件，让迟到、修订、重复的回调与并发确认都不改乱已确认的账。

全部机构、车场、账号、车牌化名、流水、手续费与文件均为主创虚构的合成数据，不含真实商户号、支付数据、个人信息、有效凭证或第三方无权素材。

## 交付构成

| 目录 | 内容 |
| --- | --- |
| task/ | 任务说明、三轮真实反馈原文、验收标准、契约与环境 |
| workspace/shijie_parking/ | 初始 workspace（可启动、旧现金/月卡功能可用、联调实现不完整） |
| solution/ | 参考解（覆盖文件 + 应用脚本 + 设计说明 + 第二正确实现变体） |
| verifier/ | 原始自测（pytest 接口/回归/对抗 + Playwright 交互，21 用例） |
| independent-review/ | 全新上下文复核代理 reviewer-22226 依据 task/ 与公开契约独立设计的复核套件、独立网关替身、复核报告与原始日志（未读参考解源码） |
| provenance/ | 来源、作者、许可证、依赖清单与授权范围 |
| verification/ | 实跑证据、日志、截图与验收映射 |
| scripts/ | 包检查与唯一性/卫生检查脚本 |

## 一分钟跑通

环境：Python 3.12、Node 22 LTS；SQLite 随 Python 标准库提供，无需外部数据库、外网服务或真实密钥。

~~~powershell
git clone https://github.com/liaoyuqing/clawhunt-22226-shijie-parking.git
cd clawhunt-22226-shijie-parking
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -r verifier\requirements.txt
.\.venv\Scripts\python verifier\run_all.py
~~~

verifier 的 run_all.py 会在临时目录复制初始 workspace、应用参考解、安装依赖、重建种子、启动本地模拟网关与 API，然后跑 pytest（接口、回归、对抗）与 Playwright（交互）；这是原始自测。独立复核套件的运行方式见下文「独立复核」。逐步手动复现、依赖说明、逐条 AC 与证据见 task/README.md 与 verification/ac2-clean-run.txt。

## 独立复核（AC3）

首轮交付复核指出验收程序与参考解同一作者、独立 engineer 复核尚未完成。本轮由全新上下文的复核代理 reviewer-22226 仅依据 task/ 与 workspace/shijie_parking/contracts/ 独立推导用例与预期（未阅读 solution/ 源码与旧 verifier 断言），编写了 independent-review/ 下的 pytest + Playwright 黑盒套件与独立网关替身，分别在应用参考解的运行副本（ref）与初始 workspace（initial）上实跑并留原始日志。复核报告（范围、依据、用例×预期×实际、命令、日志、发现与限制、署名）见 independent-review/REPORT.md；本轮修订与复跑结果见 verification/REVISION-NOTES.md。

运行独立复核套件（先在默认位置 independent-review/blackbox/ 重建 ref 与 initial 两个被测运行副本；该辅助脚本只算运行副本，不含断言）：

~~~powershell
.\.venv\Scripts\python independent-review\verifier\prepare_blackbox.py
.\.venv\Scripts\python independent-review\verifier\run_verifier.py --target ref
.\.venv\Scripts\python independent-review\verifier\run_verifier.py --target initial
~~~

可用环境变量 IR_BLACKBOX（黑盒副本根）、IR_PYTHON（执行 pytest 的解释器，默认当前解释器）、IR_RUNS（运行日志目录）覆盖默认位置；在仓库根目录直接用该仓库的虚拟环境运行即可。ref 应 30 用例全过；initial 应 27 失败 3 通过（反向对照，退出码非 0 属于预期）。

## 许可

文档、任务书、合成数据与界面：CC BY 4.0；代码与测试：MIT；依赖许可证见 provenance/DEPENDENCIES.md。允许用于 AI 模型训练、评测与改写加工。