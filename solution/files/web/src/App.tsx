import { FormEvent, useCallback, useEffect, useState } from "react";
import { api, ApiError, getToken, setToken, User } from "./api";

type Lot = { code: string; name: string; city: string; spaces: number };
type Txn = {
  txnId: string;
  lotCode: string;
  businessDate: string;
  txnType: string;
  amountFen: number;
  signedAmountFen: number;
  feeFen: number;
  status: string;
};
type ManualRow = {
  id: number;
  lotCode: string;
  businessDate: string;
  kind: string;
  amountFen: number;
  note: string;
  createdBy: string;
  createdAt: string;
};
type Decision = {
  diffKey: string;
  decision: string;
  comment: string;
  decidedBy: string;
  decidedAt: string;
  decisionVersion: number;
};
type DiffRow = {
  diffKey: string;
  diffType: string;
  txnId: string;
  txnType: string | null;
  localSignedFen: number | null;
  gatewaySignedFen: number | null;
  localFeeFen: number | null;
  gatewayFeeFen: number | null;
  detail: string;
  decision: Decision | null;
};
type ReconSummary = {
  lotCode: string;
  businessDate: string;
  statementVersion: number;
  version: number;
  localTxnCount: number;
  gatewayTxnCount: number;
  localNetFen: number;
  gatewayNetFen: number;
  localFeeFen: number;
  gatewayFeeFen: number;
  diffCount: number;
  openDiffCount: number;
  confirmedCount: number;
  writtenOffCount: number;
  computedAt: string;
  diffTypes: string[];
};
type ReconDetail = ReconSummary & {
  diffs: DiffRow[];
  decisions: Decision[];
};
type AuditRow = {
  id: number;
  at: string;
  actor: string;
  action: string;
  lotCode: string | null;
  businessDate: string | null;
  diffKey: string | null;
  detail: string;
};

const DIFF_LABELS: Record<string, string> = {
  missing_locally: "日结有本地无",
  local_only: "本地有日结无",
  amount_mismatch: "金额不一致",
  fee_mismatch: "手续费不一致",
};

function text(value: unknown): string {
  if (value === null || value === undefined) return "-";
  return String(value);
}

function decisionLabel(decision: Decision | null): string {
  if (!decision) return "待处理";
  return decision.decision === "CONFIRMED" ? "已确认" : "已核销";
}

function csvCell(value: unknown): string {
  if (value === null || value === undefined) return "";
  const raw = String(value);
  if (raw.indexOf(",") >= 0 || raw.indexOf("\"") >= 0 || raw.indexOf("\n") >= 0) {
    return "\"" + raw.replace(/"/g, "\"\"") + "\"";
  }
  return raw;
}

export default function App() {
  const [user, setUser] = useState<User | null>(null);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [tab, setTab] = useState<"recon" | "ledger" | "audit">("recon");
  const [lots, setLots] = useState<Lot[]>([]);

  useEffect(() => {
    if (getToken()) {
      api<User>("/api/auth/me")
        .then(setUser)
        .catch(() => setToken(""));
    }
  }, []);

  useEffect(() => {
    if (!user) return;
    api<{ items: Lot[] }>("/api/lots")
      .then((res) => setLots(res.items))
      .catch(() => setError("车场加载失败"));
  }, [user]);

  const handleApiError = useCallback((err: unknown) => {
    if (err instanceof ApiError) {
      if (err.status === 401) {
        setToken("");
        setUser(null);
        return;
      }
      if (err.status === 403) {
        setError("无权限执行该操作（403）");
        return;
      }
      setError("请求失败（" + String(err.status) + "）");
      return;
    }
    setError("请求失败");
  }, []);

  async function login(event: FormEvent) {
    event.preventDefault();
    setError("");
    try {
      const res = await api<{ token: string; user: User }>("/api/auth/login", {
        method: "POST",
        body: { username, password },
      });
      setToken(res.token);
      setUser(res.user);
    } catch {
      setError("用户名或密码错误");
    }
  }

  async function logout() {
    try {
      await api("/api/auth/logout", { method: "POST" });
    } catch {
      // ignore
    }
    setToken("");
    setUser(null);
  }

  if (!user) {
    return (
      <main className="login-shell">
        <h1>石阶停车 · 日结对账台</h1>
        <form onSubmit={login} aria-label="登录">
          <label>
            用户名
            <input value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" />
          </label>
          <label>
            密码
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              autoComplete="current-password"
            />
          </label>
          <button type="submit">登录</button>
        </form>
        {error ? <p role="alert">{error}</p> : null}
      </main>
    );
  }

  const canDecide = user.role === "accountant" || user.role === "admin";

  return (
    <main className="app-shell">
      <header>
        <h1>石阶停车 · 日结对账台</h1>
        <span data-testid="role-badge">
          {user.displayName}（{user.username} · {user.role}）
        </span>
        <button type="button" onClick={() => void logout()}>
          退出
        </button>
      </header>
      <nav>
        <button type="button" className={tab === "recon" ? "active" : ""} onClick={() => setTab("recon")}>
          对账
        </button>
        <button type="button" className={tab === "ledger" ? "active" : ""} onClick={() => setTab("ledger")}>
          流水台账
        </button>
        <button type="button" className={tab === "audit" ? "active" : ""} onClick={() => setTab("audit")}>
          审计日志
        </button>
      </nav>
      {tab === "recon" ? (
        <ReconPage lots={lots} canDecide={canDecide} onError={handleApiError} />
      ) : null}
      {tab === "ledger" ? (
        <LedgerPage lots={lots} canWrite={user.role !== "auditor"} onError={handleApiError} />
      ) : null}
      {tab === "audit" ? <AuditPage onError={handleApiError} /> : null}
    </main>
  );
}

function ReconPage({
  lots,
  canDecide,
  onError,
}: {
  lots: Lot[];
  canDecide: boolean;
  onError: (err: unknown) => void;
}) {
  const [lotCode, setLotCode] = useState("");
  const [businessDate, setBusinessDate] = useState("");
  const [diffType, setDiffType] = useState("");
  const [rows, setRows] = useState<ReconSummary[]>([]);
  const [detail, setDetail] = useState<ReconDetail | null>(null);
  const [conflict, setConflict] = useState("");
  const [busy, setBusy] = useState(false);
  const [loaded, setLoaded] = useState(false);

  const loadList = useCallback(async () => {
    const params = new URLSearchParams();
    if (lotCode) params.set("lotCode", lotCode);
    if (businessDate) params.set("businessDate", businessDate);
    if (diffType) params.set("diffType", diffType);
    const query = params.toString();
    try {
      const res = await api<{ items: ReconSummary[] }>("/api/reconciliations" + (query ? "?" + query : ""));
      setRows(res.items);
      setLoaded(true);
    } catch (err) {
      onError(err);
    }
  }, [lotCode, businessDate, diffType, onError]);

  useEffect(() => {
    void loadList();
  }, [loadList]);

  async function submitFilter(event: FormEvent) {
    event.preventDefault();
    setErrorText("");
    setConflict("");
    await loadList();
  }

  const [errorText, setErrorText] = useState("");

  async function openDetail(row: { lotCode: string; businessDate: string }) {
    setConflict("");
    setErrorText("");
    try {
      const res = await api<ReconDetail>("/api/reconciliations/" + row.lotCode + "/" + row.businessDate);
      setDetail(res);
    } catch (err) {
      onError(err);
    }
  }

  async function decide(diffKey: string, decision: string) {
    if (!detail || busy) return;
    setBusy(true);
    setConflict("");
    setErrorText("");
    try {
      const res = await api<ReconDetail>(
        "/api/reconciliations/" + detail.lotCode + "/" + detail.businessDate + "/decisions",
        {
          method: "POST",
          body: { diffKey, decision, comment: "", version: detail.version },
        }
      );
      setDetail(res);
      void loadList();
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        const payload = err.detail as { code?: string; current?: ReconDetail } | null;
        setConflict("版本冲突：数据已被他人更新，已刷新为最新状态，请核对后重试。");
        if (payload && payload.current) setDetail(payload.current);
        void loadList();
      } else if (err instanceof ApiError && err.status === 403) {
        setErrorText("无权限执行该操作（403）");
      } else if (err instanceof ApiError && err.status === 404) {
        setErrorText("差异项不存在（404），已刷新明细");
        void openDetail({ lotCode: detail.lotCode, businessDate: detail.businessDate });
      } else {
        onError(err);
      }
    } finally {
      setBusy(false);
    }
  }

  function exportCsv() {
    if (!detail) return;
    const header = "diffKey,diffType,txnId,txnType,localSignedFen,gatewaySignedFen,localFeeFen,gatewayFeeFen,decision";
    const lines = detail.diffs.map((row) =>
      [
        row.diffKey,
        row.diffType,
        row.txnId,
        row.txnType,
        row.localSignedFen,
        row.gatewaySignedFen,
        row.localFeeFen,
        row.gatewayFeeFen,
        row.decision ? row.decision.decision : "",
      ]
        .map(csvCell)
        .join(",")
    );
    const content = "\ufeff" + [header].concat(lines).join("\r\n") + "\r\n";
    const blob = new Blob([content], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = "reconciliation-" + detail.lotCode + "-" + detail.businessDate + ".csv";
    document.body.appendChild(anchor);
    anchor.click();
    document.body.removeChild(anchor);
    URL.revokeObjectURL(url);
  }

  return (
    <section aria-label="对账">
      <form onSubmit={submitFilter} aria-label="对账筛选" className="filters">
        <label>
          车场
          <select value={lotCode} onChange={(e) => setLotCode(e.target.value)}>
            <option value="">全部车场</option>
            {lots.map((lot) => (
              <option key={lot.code} value={lot.code}>
                {lot.code} {lot.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          营业日
          <input value={businessDate} onChange={(e) => setBusinessDate(e.target.value)} />
        </label>
        <label>
          差异类型
          <select value={diffType} onChange={(e) => setDiffType(e.target.value)}>
            <option value="">全部类型</option>
            <option value="missing_locally">日结有本地无</option>
            <option value="local_only">本地有日结无</option>
            <option value="amount_mismatch">金额不一致</option>
            <option value="fee_mismatch">手续费不一致</option>
          </select>
        </label>
        <button type="submit">查询</button>
      </form>
      {errorText ? <p role="alert">{errorText}</p> : null}
      {conflict ? (
        <p role="alert" data-testid="conflict-banner" className="conflict">
          {conflict}
        </p>
      ) : null}
      <table>
        <thead>
          <tr>
            <th>车场</th>
            <th>营业日</th>
            <th>对账版本</th>
            <th>日结版本</th>
            <th>差异数</th>
            <th>待处理</th>
            <th>已确认</th>
            <th>已核销</th>
            <th>本地结清分</th>
            <th>日结结清分</th>
            <th>明细</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.lotCode + row.businessDate}>
              <td>{row.lotCode}</td>
              <td>{row.businessDate}</td>
              <td>{row.version}</td>
              <td>{row.statementVersion}</td>
              <td>{row.diffCount}</td>
              <td>{row.openDiffCount}</td>
              <td>{row.confirmedCount}</td>
              <td>{row.writtenOffCount}</td>
              <td>{row.localNetFen}</td>
              <td>{row.gatewayNetFen}</td>
              <td>
                <button type="button" onClick={() => void openDetail(row)}>
                  {row.lotCode + " " + row.businessDate}
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {loaded && rows.length === 0 ? <p className="muted">没有符合条件的对账记录。</p> : null}
      {detail ? (
        <div className="detail" aria-label="对账明细">
          <h2>
            {detail.lotCode} · {detail.businessDate} 差异明细
          </h2>
          <p className="summary-line" data-testid="detail-version">
            对账版本 {detail.version} · 日结版本 {detail.statementVersion} · 本地流水 {detail.localTxnCount} 笔 /
            日结 {detail.gatewayTxnCount} 笔 · 手续费 本地 {detail.localFeeFen} / 日结 {detail.gatewayFeeFen}
          </p>
          <p>
            结清额 本地 {detail.localNetFen} 分 / 日结 {detail.gatewayNetFen} 分
          </p>
          <button type="button" onClick={exportCsv}>
            导出差异
          </button>
          <table>
            <thead>
              <tr>
                <th>差异键</th>
                <th>差异类型</th>
                <th>交易类型</th>
                <th>本地分金额</th>
                <th>日结分金额</th>
                <th>本地手续费</th>
                <th>日结手续费</th>
                <th>人工决定</th>
                {canDecide ? <th>操作</th> : null}
              </tr>
            </thead>
            <tbody>
              {detail.diffs.map((diff) => (
                <tr key={diff.diffKey} data-testid={"diff-row-" + diff.diffKey}>
                  <td>{diff.diffKey}</td>
                  <td>{DIFF_LABELS[diff.diffType] || diff.diffType}</td>
                  <td>{text(diff.txnType)}</td>
                  <td>{text(diff.localSignedFen)}</td>
                  <td>{text(diff.gatewaySignedFen)}</td>
                  <td>{text(diff.localFeeFen)}</td>
                  <td>{text(diff.gatewayFeeFen)}</td>
                  <td>{decisionLabel(diff.decision)}</td>
                  {canDecide ? (
                    <td>
                      <button type="button" disabled={busy} onClick={() => void decide(diff.diffKey, "CONFIRMED")}>
                        确认
                      </button>
                      <button type="button" disabled={busy} onClick={() => void decide(diff.diffKey, "WRITTEN_OFF")}>
                        核销
                      </button>
                    </td>
                  ) : null}
                </tr>
              ))}
            </tbody>
          </table>
          {detail.diffs.length === 0 ? <p className="muted">该车场当日无差异。</p> : null}
        </div>
      ) : null}
    </section>
  );
}

function LedgerPage({
  lots,
  canWrite,
  onError,
}: {
  lots: Lot[];
  canWrite: boolean;
  onError: (err: unknown) => void;
}) {
  const [filterLot, setFilterLot] = useState("");
  const [filterDate, setFilterDate] = useState("");
  const [filterType, setFilterType] = useState("");
  const [txns, setTxns] = useState<Txn[]>([]);
  const [total, setTotal] = useState(0);
  const [manual, setManual] = useState<ManualRow[]>([]);
  const [errorText, setErrorText] = useState("");
  const [form, setForm] = useState({
    lotCode: "L01",
    businessDate: "2027-04-01",
    kind: "cash",
    amountFen: "1500",
    note: "",
  });

  const loadManual = useCallback(async () => {
    try {
      const res = await api<{ items: ManualRow[] }>("/api/ledger/manual");
      setManual(res.items);
    } catch (err) {
      onError(err);
    }
  }, [onError]);

  const loadTxns = useCallback(async () => {
    const params = new URLSearchParams();
    if (filterLot) params.set("lotCode", filterLot);
    if (filterDate) params.set("businessDate", filterDate);
    if (filterType) params.set("txnType", filterType);
    params.set("limit", "200");
    try {
      const res = await api<{ items: Txn[]; total: number }>("/api/transactions?" + params.toString());
      setTxns(res.items);
      setTotal(res.total);
    } catch (err) {
      onError(err);
    }
  }, [filterLot, filterDate, filterType, onError]);

  useEffect(() => {
    void loadManual();
  }, [loadManual]);

  useEffect(() => {
    void loadTxns();
  }, [loadTxns]);

  async function submitFilter(event: FormEvent) {
    event.preventDefault();
    setErrorText("");
    await loadTxns();
  }

  async function submitManual(event: FormEvent) {
    event.preventDefault();
    setErrorText("");
    try {
      const amount = Number(form.amountFen);
      if (!Number.isInteger(amount)) {
        setErrorText("金额（分）须为整数");
        return;
      }
      await api("/api/ledger/manual", {
        method: "POST",
        body: {
          lotCode: form.lotCode,
          businessDate: form.businessDate,
          kind: form.kind,
          amountFen: amount,
          note: form.note,
        },
      });
      setForm({ ...form, note: "" });
      await loadManual();
    } catch (err) {
      if (err instanceof ApiError && err.status === 403) {
        setErrorText("无权限执行该操作（403）");
      } else if (err instanceof ApiError && err.status === 422) {
        setErrorText("登记参数无效（422）");
      } else {
        onError(err);
      }
    }
  }

  return (
    <section aria-label="流水台账">
      <form onSubmit={submitFilter} aria-label="流水筛选" className="filters">
        <label>
          车场
          <select value={filterLot} onChange={(e) => setFilterLot(e.target.value)}>
            <option value="">全部车场</option>
            {lots.map((lot) => (
              <option key={lot.code} value={lot.code}>
                {lot.code} {lot.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          营业日
          <input value={filterDate} onChange={(e) => setFilterDate(e.target.value)} />
        </label>
        <label>
          类型
          <select value={filterType} onChange={(e) => setFilterType(e.target.value)}>
            <option value="">全部</option>
            <option value="PAY">PAY</option>
            <option value="REFUND">REFUND</option>
          </select>
        </label>
        <button type="submit">查询</button>
        <span className="muted">共 {total} 笔（当前显示最多 200 笔）</span>
      </form>
      {errorText ? <p role="alert">{errorText}</p> : null}
      <table>
        <thead>
          <tr>
            <th>txnId</th>
            <th>车场</th>
            <th>营业日</th>
            <th>类型</th>
            <th>金额分</th>
            <th>带符号金额分</th>
            <th>手续费分</th>
            <th>状态</th>
            <th>来源</th>
          </tr>
        </thead>
        <tbody>
          {txns.map((row) => (
            <tr key={row.txnId}>
              <td>{row.txnId}</td>
              <td>{row.lotCode}</td>
              <td>{row.businessDate}</td>
              <td>{row.txnType}</td>
              <td>{row.amountFen}</td>
              <td>{row.signedAmountFen}</td>
              <td>{row.feeFen}</td>
              <td>{row.status}</td>
              <td>{row.txnType === "PAY" ? "PAY" : "REFUND"}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <h2>手工台账</h2>
      <form onSubmit={submitManual} aria-label="手工台账" className="filters">
        <label>
          车场
          <select value={form.lotCode} onChange={(e) => setForm({ ...form, lotCode: e.target.value })}>
            {lots.map((lot) => (
              <option key={lot.code} value={lot.code}>
                {lot.code} {lot.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          营业日
          <input value={form.businessDate} onChange={(e) => setForm({ ...form, businessDate: e.target.value })} />
        </label>
        <label>
          类型
          <select value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })}>
            <option value="cash">现金</option>
            <option value="monthly_card">月卡</option>
          </select>
        </label>
        <label>
          金额（分）
          <input value={form.amountFen} onChange={(e) => setForm({ ...form, amountFen: e.target.value })} />
        </label>
        <label>
          备注
          <input value={form.note} onChange={(e) => setForm({ ...form, note: e.target.value })} />
        </label>
        <button type="submit" disabled={!canWrite}>
          登记
        </button>
        {!canWrite ? <span className="muted">审计角色只读</span> : null}
      </form>
      <table>
        <thead>
          <tr>
            <th>编号</th>
            <th>车场</th>
            <th>营业日</th>
            <th>类型</th>
            <th>金额分</th>
            <th>备注</th>
            <th>登记人</th>
          </tr>
        </thead>
        <tbody>
          {manual.map((row) => (
            <tr key={row.id}>
              <td>{row.id}</td>
              <td>{row.lotCode}</td>
              <td>{row.businessDate}</td>
              <td>{row.kind}</td>
              <td>{row.amountFen}</td>
              <td>{row.note}</td>
              <td>{row.createdBy}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

function AuditPage({ onError }: { onError: (err: unknown) => void }) {
  const [rows, setRows] = useState<AuditRow[]>([]);
  const [total, setTotal] = useState(0);
  const [errorText, setErrorText] = useState("");
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    api<{ items: AuditRow[]; total: number }>("/api/audit?limit=200")
      .then((res) => {
        setRows(res.items);
        setTotal(res.total);
        setLoaded(true);
      })
      .catch((err) => {
        if (err instanceof ApiError && err.status === 403) {
          setErrorText("无权限访问审计日志（403）");
          setLoaded(true);
        } else {
          onError(err);
        }
      });
  }, [onError]);

  return (
    <section aria-label="审计日志">
      <h2>审计日志</h2>
      {errorText ? <p role="alert">{errorText}</p> : null}
      {!errorText && loaded ? <p className="muted">共 {total} 条</p> : null}
      {!errorText ? (
        <table>
          <thead>
            <tr>
              <th>编号</th>
              <th>时间</th>
              <th>操作者</th>
              <th>动作</th>
              <th>车场</th>
              <th>营业日</th>
              <th>差异键</th>
              <th>详情</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.id}>
                <td>{row.id}</td>
                <td>{row.at}</td>
                <td>{row.actor}</td>
                <td>{row.action}</td>
                <td>{text(row.lotCode)}</td>
                <td>{text(row.businessDate)}</td>
                <td>{text(row.diffKey)}</td>
                <td className="detail-cell">{row.detail}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}
    </section>
  );
}
