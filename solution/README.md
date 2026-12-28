# 参考解说明

solution/files/ 下是覆盖到初始 workspace（workspace/shijie_parking）的参考实现；solution/apply.py 负责就地应用。

## 应用

~~~powershell
py -3.12 solution\apply.py --workspace workspace\shijie_parking
~~~

随后按 workspace README 重新执行种子、启动 API 与构建前端即可。

## 修复清单

| 问题 | 参考解修复 | 文件 |
| --- | --- | --- |
| 只拉第一页、重复游标死循环 | 跟随 nextCursor 直至为空，去重 txnId，游标回环即停 | api/app/gateway_client.py |
| 营业日按 UTC 切日 | occurredAt 统一换算 UTC+08:00 后取日期 | api/app/timeutil.py |
| 角色校验形同虚设 | require_roles 真正校验角色，写接口与审计读接口全部强制 | api/app/deps.py |
| 回调不验签、不去重、按到达顺序覆盖 | HMAC-SHA256(timestamp+"."+rawBody)、300 秒窗、eventId 持久去重（同体回旧回执、异体 409）、状态只进不退 | api/app/webhooks.py、api/app/routers/webhooks.py |
| CSV 按逗号硬切、旧版覆盖新版 | 标准 csv 解析、BOM 感知、整数分、statementVersion 只进不退（旧版 409、同版同内容幂等） | api/app/statements.py |
| 只按 txnId 对账、退款未取负、无手续费核对 | 按 txnId+类型+带符号分逐项匹配，四类差异，退款取负，手续费相等 | api/app/reconcile.py |
| 重算清除人工决定、并发确认互相覆盖 | 重算保留人工决定并写审计；decision 必带 version，条件更新，冲突 409 附最新状态；串行写锁 | api/app/reconcile.py、api/app/routers/reconciliations.py、api/app/lock.py |
| 前端无差异筛选/明细/导出/冲突提示 | 新对账页：车场/营业日/差异类型筛选、明细、确认/核销、409 冲突提示刷新、带 BOM 的差异 CSV 导出；旧流水/手工台账保留 | web/src/App.tsx |

## 运行

~~~powershell
cd workspace\shijie_parking
$env:PYTHONPATH = "api"
py -3.12 -m app.seed
py -3.12 -m pytest tests -q
cd web; npm ci; npm run build
~~~

详细设计与第二正确实现（CAS 变体）见 solution/notes/design.md。
