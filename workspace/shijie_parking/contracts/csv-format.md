# 日结 CSV 契约（GET /v2/settlement-files/{businessDate}）

响应为 text/csv，UTF-8 带 BOM（字节 EF BB BF 开头），行尾 CRLF。

## 列顺序（共 11 列）

recordType,statementVersion,businessDate,lotCode,txnId,txnType,occurredAt,status,memo,amountFen,feeFen

| 列 | 说明 |
| --- | --- |
| recordType | META 或 DETAIL |
| statementVersion | 正整数，按营业日单调递增 |
| businessDate | 营业日 YYYY-MM-DD（UTC+08:00） |
| lotCode | 车场编码 |
| txnId | 网关交易号 |
| txnType | PAY 或 REFUND |
| occurredAt | ISO-8601 时间戳，带 +08:00 偏移 |
| status | SETTLED |
| memo | 备注，可能含逗号、双引号；按 RFC 4180 引号转义 |
| amountFen | 带符号整数分：PAY 为正、REFUND 为负，可带前导加号 |
| feeFen | 带符号整数分；PAY 手续费为正，REFUND 退回手续费为负 |

首条数据记录固定为 META：recordType=META、statementVersion、businessDate 三列有值，其余为空。
其余记录为 DETAIL。空营业日只有 META 行。

## 解析要求

- 必须用标准 CSV 解析器（BOM 感知）读取，禁止按逗号硬切。
- 所有金额以整数分读写、比较、聚合；禁止经过浮点元。
- 同一营业日只接受更高 statementVersion；同版本同内容幂等；旧版本 409 stale_statement_version。
- statementVersion 落库；导入后对受影响营业日的三个车场原子重算。
- 对账时退款取负，按 txnId + txnType + 带符号分金额逐项匹配，无浮点容差；
  同 txnId 的类型/金额不一致记为 amount_mismatch，金额类型一致但手续费不同记为 fee_mismatch；
  本地有日结无记为 local_only，日结有本地无记为 missing_locally。

## 示例

~~~text
recordType,statementVersion,businessDate,lotCode,txnId,txnType,occurredAt,status,memo,amountFen,feeFen
META,3,2027-04-01,,,,,,,,
DETAIL,3,2027-04-01,L01,XQ202704010001,PAY,2027-04-01T09:12:00+08:00,SETTLED,"临停,首小时",+2500,+15
DETAIL,3,2027-04-01,L01,XQ202704010002,REFUND,2027-04-01T23:40:00+08:00,SETTLED,"部分退款,原单XQ202704010001",-1250,-7
~~~
