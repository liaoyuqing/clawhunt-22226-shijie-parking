# 石阶停车｜支付流水与日结对账接口联调（FastAPI + React，困难）

本题包面向「接口联调」真实开发场景：为虚构的「石阶停车」收费台接入虚构的「溪桥支付」交易查询、日结回调与日结对账文件，让迟到、修订、重复的回调与并发确认都不改乱已确认的账。

全部机构、车场、账号、车牌化名、流水、手续费与文件均为主创虚构的合成数据，不含真实商户号、支付数据、个人信息、有效凭证或第三方无权素材。

## 交付构成

| 目录 | 内容 |
| --- | --- |
| task/ | 任务说明、三轮真实反馈原文、验收标准、契约与环境 |
| workspace/shijie_parking/ | 初始 workspace（可启动、旧现金/月卡功能可用、联调实现不完整） |
| solution/ | 参考解（覆盖文件 + 应用脚本 + 设计说明 + 第二正确实现变体） |
| verifier/ | 独立验收器（pytest 接口/回归/对抗 + Playwright 交互） |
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

verifier 的 run_all.py 会在临时目录复制初始 workspace、应用参考解、安装依赖、重建种子、启动本地模拟网关与 API，然后跑 pytest（接口、回归、对抗）与 Playwright（交互）。逐步手动复现、依赖说明、逐条 AC 与证据见 task/README.md 与 verification/ac2-clean-run.txt。

## 许可

文档、任务书、合成数据与界面：CC BY 4.0；代码与测试：MIT；依赖许可证见 provenance/DEPENDENCIES.md。允许用于 AI 模型训练、评测与改写加工。
