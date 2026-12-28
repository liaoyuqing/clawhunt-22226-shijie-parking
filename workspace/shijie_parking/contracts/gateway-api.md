# 溪桥网关契约（收费台作为客户端）

所有 /v2 请求需带请求头 X-Api-Key（本地默认 xiqiao-local-key）。

## GET /v2/transactions

查询参数：

- lotCode：车场编码，必填
- businessDate：营业日 YYYY-MM-DD，必填；网关按 occurredAt 的 UTC+08:00 日期过滤与分页
- cursor：可选；上一页响应的 nextCursor 原样回传

响应 200：

~~~json
{
  "items": [
    {
      "txnId": "XQ202704010001",
      "lotCode": "L01",
      "txnType": "PAY",
      "amountFen": 2500,
      "feeFen": 15,
      "occurredAt": "2027-04-01T09:12:00+08:00",
      "status": "SETTLED",
      "memo": "临停,首小时"
    }
  ],
  "nextCursor": "b2Zmc2V0Ojc="
}
~~~

- amountFen 为正整数分；txnType=REFUND 时对账与汇总取负。
- nextCursor 为 null 表示没有下一页；游标可能被网关重复给出，客户端必须去重并在游标未前进时停止。
- 客户端按 txnId 幂等落库，并把 occurredAt 换算为 UTC+08:00 营业日。

## GET /v2/settlement-files/{businessDate}

返回日结 CSV（UTF-8 BOM），列与解析要求见 csv-format.md。响应头 X-Statement-Version 给出当前版本。

## 本地模拟器控制口（仅本地开发）

mock_gateway 提供 /__control/reset、/__control/cursor、/__control/page-size、/__control/statement-version、
/__control/transactions、/__control/transactions/delete、/__control/requests，用于注入重复游标、修订版本、
额外/篡改流水与查看请求记录。响应体结构为 JSON，方法为 POST（reset 无请求体）。
