# 回调签名契约

溪桥支付向石阶停车收费台推送日结/交易事件时，使用共享密钥对原始请求体签名。

## 请求头

| 头 | 含义 |
| --- | --- |
| X-Timestamp | Unix 秒字符串，十进制整数 |
| X-Signature | 小写十六进制 HMAC-SHA256 摘要 |

## 算法

1. 读取原始请求体字节 rawBody（验签前不得重新序列化 JSON）。
2. 拼接待签串：X-Timestamp 的字符串 + "." + rawBody 字节。
3. 以 UTF-8 编码共享密钥 secret，HMAC-SHA256 计算摘要，取小写十六进制。
4. 与 X-Signature 常量时间比较。

等价伪代码：

~~~text
signature = hex(hmac_sha256(key = secret, msg = timestamp + "." + rawBody))
~~~

## 时间窗

服务端当前 Unix 秒与 X-Timestamp 的绝对差不得超过 300 秒；缺失头、非数字时间戳、签名不符或超窗一律 401。
校验通过后按 eventId 持久去重，再处理事件。

## 事件类型

| eventType | 含义 | data.txnType | data.status |
| --- | --- | --- | --- |
| transaction.authorized | 交易已授权，尚未结清 | PAY | AUTH |
| transaction.settled | 交易已结清，计入日结 | PAY | SETTLED |
| transaction.refunded | 部分/全额退款，新增负向流水 | REFUND | SETTLED |

## 幂等与乱序

- 同 eventId、同原始请求体：返回首次处理时持久化的回执，不重复改账。
- 同 eventId、不同请求体：409，detail.code=event_conflict。
- 状态只进不退：AUTH 秩 1、SETTLED 秩 2；迟到的 AUTH 不得把 SETTLED 改回 AUTH。
- 重复推送、乱序推送、先退款后结清均以最终一致落账为准；回执可含 duplicate=true 标记重放。

## 本地密钥

模拟器默认密钥见 README；真实接入时由环境变量 SHIJIE_WEBHOOK_SECRET 提供，不写入仓库与日志。
