import { ArrowLeft, ArrowRight, Brain, Clock, Mail, SlidersHorizontal, UserRound } from "lucide-react";
import { CommerceLoading, CommerceNotice, money, StatusBadge, statusLabel } from "./components/CommerceUI";
import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "./services/api";
import type { components } from "./types/types.gen";

export function Settings({ token }: { token: string }) {
  const [notice, setNotice] = useState("");
  const [clearing, setClearing] = useState(false);
  const [account, setAccount] = useState<components["schemas"]["MeResponse"]["user"] | null>(null);
  const [accountError, setAccountError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    api<components["schemas"]["MeResponse"]>("/api/me", token, { signal: controller.signal })
      .then(result => { if (!controller.signal.aborted) setAccount(result.user); })
      .catch(error => { if (!controller.signal.aborted) setAccountError(String(error)); });
    return () => controller.abort();
  }, [token]);
  async function clearMemory() {
    setNotice("");
    setClearing(true);
    try {
      await api("/api/me/preferences", token, { method: "DELETE" });
      setNotice("Recommendation memory cleared.");
    } catch (error) { setNotice(String(error)); }
    finally { setClearing(false); }
  }
  return <section className="page commerce-page">
    <div className="commerce-heading"><div><h1>Settings</h1><p>Manage your account and how Genie personalises recommendations.</p></div></div>
    <div className="settings-grid">
      <article className="commerce-panel settings-card">
        <span className="commerce-icon"><UserRound size={21} aria-hidden="true" /></span>
        <h2>Account</h2>
        {account ? <dl className="account-fields">
          <div><dt>Name</dt><dd>{account.name}</dd></div>
          {account.email && <div><dt><Mail size={15} aria-hidden="true" /> Email</dt><dd>{account.email}</dd></div>}
        </dl> : accountError ? <p role="alert">{accountError}</p> : <CommerceLoading label="Loading account" />}
      </article>
      <article className="commerce-panel settings-card">
        <span className="commerce-icon"><SlidersHorizontal size={21} aria-hidden="true" /></span>
        <h2>Food and delivery</h2>
        <p>Manage your diet, allergens, budget, and delivery address.</p>
        <Link to="/preferences">Food preferences and delivery address <ArrowRight size={16} aria-hidden="true" /></Link>
      </article>
      <article className="commerce-panel settings-card">
        <span className="commerce-icon"><Brain size={21} aria-hidden="true" /></span>
        <h2>Recommendation memory</h2>
        <p>Clear preferences learned from your order history.</p>
        <div><button type="button" disabled={clearing} onClick={() => void clearMemory()}>{clearing ? "Clearing…" : "Clear learned preferences"}</button></div>
        {notice && <p role="status">{notice}</p>}
      </article>
    </div>
  </section>;
}

export function OrderDetail({ token }: { token: string }) {
  const { id } = useParams();
  const [order, setOrder] = useState<components["schemas"]["OrderView"] | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    const refresh = () => void api<components["schemas"]["OrderView"]>("/api/orders/" + id, token, { signal: controller.signal })
      .then(result => { if (!controller.signal.aborted) { setOrder(result); setError(""); } })
      .catch(cause => { if (!controller.signal.aborted) setError(String(cause)); });
    refresh();
    const timer = setInterval(refresh, 5000);
    return () => { controller.abort(); clearInterval(timer); };
  }, [id, token]);
  return <section className="page commerce-page">
    <Link className="commerce-back" to="/orders"><ArrowLeft size={17} aria-hidden="true" /> Back to orders</Link>
    <div className="commerce-heading"><h1>{order?.order_no || "Order details"}</h1>{order && <StatusBadge status={order.status} />}</div>
    {error && <CommerceNotice title="Order tracking is unavailable" error><p>{error}</p></CommerceNotice>}
    {!order && !error && <CommerceLoading label="Loading order" />}
    {order && <div className="cart-grid">
      <article className="commerce-panel">
        <h2>{order.restaurant.name}</h2>
        <ul className="order-lines">{order.items.map(line => <li key={line.dish_id}>
          <span>{line.quantity} × {line.name}</span><strong>{money(line.line_total)}</strong>
        </li>)}</ul>
        <div className="order-total"><span>Total</span><strong>{money(order.total)}</strong></div>
        {order.status !== "DELIVERED" && order.status !== "CANCELLED" &&
          <p className="commerce-inline"><Clock size={16} aria-hidden="true" /> Delivery estimate: {order.eta_minutes} min</p>}
      </article>
      <article className="commerce-panel">
        <h2>Tracking history</h2>
        <ol className="order-timeline">{order.history.map(entry => <li key={entry.at + entry.status}>
          <strong>{statusLabel(entry.status)}</strong>
          <time dateTime={entry.at}>{new Date(entry.at).toLocaleString()}</time>
        </li>)}</ol>
      </article>
    </div>}
  </section>;
}

export function EvaluationConsole({token}:{token:string}) {
  const [result,setResult]=useState("");
  return <section className="page"><h1>Development evaluation</h1><p>Inspect the current user's suggestion response.</p><button onClick={()=>void api("/api/suggestions",token).then(value=>setResult(JSON.stringify(value,null,2))).catch(error=>setResult(String(error)))}>Evaluate suggestions</button><pre>{result}</pre></section>;
}
