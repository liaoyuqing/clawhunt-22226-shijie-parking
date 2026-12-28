import { FormEvent, useEffect, useState } from "react";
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
};
type Recon = {
  lotCode: string;
  businessDate: string;
  diffCount: number;
  version: number;
  localNetFen: number;
  gatewayNetFen: number;
  diffs?: { diffKey: string; diffType: string; txnId: string }[];
};

export default function App() {
  const [user, setUser] = useState<User | null>(null);
  const [username, setUsername] = useState("shouyin_lin");
  const [password, setPassword] = useState("Cashier#2027");
  const [error, setError] = useState("");
  const [tab, setTab] = useState<"ledger" | "recon">("ledger");
  const [lots, setLots] = useState<Lot[]>([]);
  const [txns, setTxns] = useState<Txn[]>([]);
  const [manual, setManual] = useState<ManualRow[]>([]);
  const [recons, setRecons] = useState<Recon[]>([]);
  const [detail, setDetail] = useState<Recon | null>(null);
  const [form, setForm] = useState({
    lotCode: "L01",
    businessDate: "2027-04-01",
    kind: "cash",
    amountFen: "1500",
    note: "",
  });

  useEffect(() => {
    if (getToken()) {
      api<User>("/api/auth/me")
        .then(setUser)
        .catch(() => setToken(""));
    }
  }, []);

  useEffect(() => {
    if (!user) return;
    api<{ items: Lot[] }>("/api/lots").then((res) => setLots(res.items)).catch(() => setError("车场加载失败"));
    void loadLedger();
    void loadRecons();
  }, [user]);

  async function loadLedger() {
    try {
      const t = await api<{ items: Txn[] }>("/api/transactions?limit=50");
      setTxns(t.items);
      const m = await api<{ items: ManualRow[] }>("/api/ledger/manual");
      setManual(m.items);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "加载失败");
    }
  }

  async function loadRecons() {
    try {
      const r = await api<{ items: Recon[] }>("/api/reconciliations");
      setRecons(r.items);
    } catch {
      setRecons([]);
    }
  }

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

  async function submitManual(event: FormEvent) {
    event.preventDefault();
    setError("");
    try {
      await api("/api/ledger/manual", {
        method: "POST",
        body: {
          lotCode: form.lotCode,
          businessDate: form.businessDate,
          kind: form.kind,
          amountFen: Number(form.amountFen),
          note: form.note,
        },
      });
      await loadLedger();
    } catch (err) {
      setError(err instanceof ApiError ? "登记失败：" + err.status : "登记失败");
    }
  }

  async function openDetail(row: Recon) {
    try {
      const res = await api<Recon>("/api/reconciliations/" + row.lotCode + "/" + row.businessDate);
      setDetail(res);
    } catch {
      setError("明细加载失败");
    }
  }

  if (!user) {
    return (
      <main className="login-shell">
        <h1>石阶停车 · 旧日结台</h1>
        <form onSubmit={login} aria-label="登录">
          <label>
            用户名
            <input value={username} onChange={(e) => setUsername(e.target.value)} />
          </label>
          <label>
            密码
            <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} />
          </label>
          <button type="submit">登录</button>
        </form>
        {error ? <p role="alert">{error}</p> : null}
      </main>
    );
  }

  return (
    <main className="app-shell">
      <header>
        <h1>石阶停车 · 旧日结台</h1>
        <span data-testid="role-badge">{user.displayName}（{user.role}）</span>
        <button type="button" onClick={() => void logout()}>退出</button>
      </header>
      <nav>
        <button type="button" onClick={() => setTab("ledger")}>流水台账</button>
        <button type="button" onClick={() => setTab("recon")}>对账</button>
      </nav>
      {error ? <p role="alert">{error}</p> : null}
      {tab === "ledger" ? (
        <section>
          <h2>近期流水</h2>
          <table>
            <thead>
              <tr><th>txnId</th><th>车场</th><th>营业日</th><th>类型</th><th>金额分</th><th>手续费分</th><th>状态</th></tr>
            </thead>
            <tbody>
              {txns.map((row) => (
                <tr key={row.txnId}>
                  <td>{row.txnId}</td><td>{row.lotCode}</td><td>{row.businessDate}</td>
                  <td>{row.txnType}</td><td>{row.amountFen}</td><td>{row.feeFen}</td><td>{row.status}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <h2>手工台账</h2>
          <form onSubmit={submitManual} aria-label="手工登记">
            <label>
              车场
              <select value={form.lotCode} onChange={(e) => setForm({ ...form, lotCode: e.target.value })}>
                {lots.map((lot) => <option key={lot.code} value={lot.code}>{lot.code}</option>)}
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
            <button type="submit">登记</button>
          </form>
          <table>
            <thead>
              <tr><th>编号</th><th>车场</th><th>营业日</th><th>类型</th><th>金额分</th><th>备注</th><th>登记人</th></tr>
            </thead>
            <tbody>
              {manual.map((row) => (
                <tr key={row.id}>
                  <td>{row.id}</td><td>{row.lotCode}</td><td>{row.businessDate}</td>
                  <td>{row.kind}</td><td>{row.amountFen}</td><td>{row.note}</td><td>{row.createdBy}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      ) : (
        <section>
          <h2>日结对账（旧版）</h2>
          <button type="button" onClick={() => void loadRecons()}>刷新</button>
          <table>
            <thead>
              <tr><th>车场</th><th>营业日</th><th>版本</th><th>差异数</th><th>本地结清分</th><th>日结结清分</th><th>操作</th></tr>
            </thead>
            <tbody>
              {recons.map((row) => (
                <tr key={row.lotCode + row.businessDate}>
                  <td>{row.lotCode}</td><td>{row.businessDate}</td><td>{row.version}</td>
                  <td>{row.diffCount}</td><td>{row.localNetFen}</td><td>{row.gatewayNetFen}</td>
                  <td><button type="button" onClick={() => void openDetail(row)}>{row.lotCode} {row.businessDate}</button></td>
                </tr>
              ))}
            </tbody>
          </table>
          {detail ? (
            <div>
              <h3>{detail.lotCode} {detail.businessDate} 差异（旧版）</h3>
              <ul>
                {(detail.diffs || []).map((diff) => (
                  <li key={diff.diffKey}>{diff.diffKey} · {diff.diffType}</li>
                ))}
              </ul>
            </div>
          ) : null}
        </section>
      )}
    </main>
  );
}
