import { OrderTiming, pollWhileVisible } from "./LiveTiming";
import { ArrowRight, Radio } from "lucide-react";
import { motion, useReducedMotion } from "motion/react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../services/api";
import type { components } from "../types/types.gen";
import { CommerceLoading, CommerceNotice, money, StatusBadge } from "./CommerceUI";

export function OrdersPage({ token }: { token: string }) {
  const [orders, setOrders] = useState<components["schemas"]["OrderView"][]>([]);
  const reduce = useReducedMotion();
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [retry, setRetry] = useState(0);
  const [selected, setSelected] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    const stop = pollWhileVisible(() => api<{ orders: typeof orders }>("/api/orders", token, { signal: controller.signal })
      .then(data => {
        if (controller.signal.aborted) return;
        setOrders(current => data.orders.map(order => {
          const previous = current.find(item => item.order_id === order.order_id);
          return previous && Date.parse(previous.server_now) > Date.parse(order.server_now) ? previous : order;
        }));
        setSelected(current => current || data.orders[0]?.order_no || "");
        setLoadError("");
      })
      .catch(error => { if (!controller.signal.aborted) setLoadError(String(error)); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); }), 5000);
    return () => { stop(); controller.abort(); };
  }, [token, retry]);
  useEffect(() => {
    if (!selected) return;
    const controller = new AbortController();
    let stopped = false; let delay = 1000; let lastEventId = "";
    async function connect() {
      try {
        const response = await fetch(`/api/orders/${selected}/events`, {signal: controller.signal, headers: {Authorization: `Bearer ${token}`, Accept: "text/event-stream", ...(lastEventId ? {"Last-Event-ID":lastEventId} : {})}});
        if (!response.ok || !response.body) throw new Error("Order stream failed");
        const reader = response.body.getReader(); const decoder = new TextDecoder(); let buffer = ""; delay = 1000;
        while (!stopped) { const chunk = await reader.read(); if (chunk.done) break; buffer += decoder.decode(chunk.value); const events = buffer.split("\n\n"); buffer = events.pop() ?? ""; for (const event of events) { const id = event.match(/^id: (.+)$/m)?.[1]; if (id) lastEventId=id; const line = event.split("data: ")[1]; if (line && (event.includes("event: tick") || event.includes("event: done") || event.includes("event: order_status"))) {
          const view = JSON.parse(line) as typeof orders[number];
          setOrders(rows => rows.map(row => row.order_id === view.order_id &&
            Date.parse(row.server_now) <= Date.parse(view.server_now) ? view : row));
        } if(event.includes("event: done")){stopped=true;break;} } }
      } catch { /* Reconnect with the last durable event ID. */ }
        if (!stopped) { await new Promise(resolve => setTimeout(resolve, delay)); delay = Math.min(delay * 2, 30000); void connect(); }
    }
    void connect(); return () => { stopped = true; controller.abort(); };
  }, [selected, token]);
  const [tab,choose]=useState("Active"), [reason,explain]=useState(""), [feedback,msg]=useState("");
  const tabs = ["Active", "Previous", "Cancelled"];
  const effectiveStatus = (order: typeof orders[number]) => order.status;
  const visible = orders.filter(order => {
    const current = effectiveStatus(order);
    return tab === (current === "CANCELLED" ? "Cancelled" : current === "DELIVERED" ? "Previous" : "Active");
  });
  return <section className="page commerce-page">
    <div className="commerce-heading"><div><h1>Orders</h1><p>Track active deliveries and look back at previous orders.</p></div></div>
    <nav className="order-filters" aria-label="Filter orders">
      {tabs.map(label => <button type="button" key={label} aria-pressed={tab === label} onClick={() => choose(label)}>{label}</button>)}
    </nav>
    {loading ? <CommerceLoading label="Loading orders" />
      : loadError ? <CommerceNotice title="Orders could not be loaded" error><p>{loadError}</p><button onClick={() => {
        setLoadError(""); setLoading(true); setRetry(value => value + 1);
      }}>Try again</button></CommerceNotice>
      : !visible.length ? <CommerceNotice title={tab === "Active" ? "No active orders" : tab === "Previous" ? "No previous orders" : "No cancelled orders"}>
        {tab === "Active" && <Link className="primary action-link" to="/restaurants">Find a meal <ArrowRight size={16} aria-hidden="true" /></Link>}
      </CommerceNotice>
      : <motion.div className="order-grid" key={tab}
        initial={reduce ? false : { opacity: 0, y: 5 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: .16 }}>
        {visible.map(order => <article className="commerce-panel order-card" key={order.order_id}>
          <div className="order-card-heading"><div>
            <h2>{order.restaurant.name}</h2>{order.delivery?.address_text && <p>Deliver to {order.delivery.address_text}, {order.delivery.city}</p>}
            <p>{order.order_no} · <time dateTime={order.placed_at}>{new Date(order.placed_at).toLocaleString()}</time></p>
          </div><StatusBadge status={effectiveStatus(order)} /></div>
          <OrderTiming order={order} />
          <ul className="order-lines">{order.items.map(item => <li key={item.dish_id}>
            <span>{item.quantity} × {item.name}</span><span>{money(item.line_total)}</span>
          </li>)}</ul>
          <div className="order-total"><span>Total</span><strong>{money(order.total)}</strong></div>
          <div className="order-card-actions">
            <Link to={"/orders/" + order.order_id}>Order details <ArrowRight size={16} aria-hidden="true" /></Link>
            {tab === "Active" && <button type="button" aria-pressed={order.order_no === selected}
              onClick={() => { setSelected(order.order_no); explain(""); }}><Radio size={16} aria-hidden="true" /> Track {order.order_no}</button>}
          </div>
          {order.order_no === selected && order.cancellable && <form className="order-cancel" onSubmit={async event => {
            event.preventDefault();
            try {
              const updated = await api<typeof order>("/api/orders/" + order.order_id + "/cancel", token, {
                method: "POST", body: JSON.stringify({ reason }),
              });
              setOrders(rows => rows.map(row => row.order_id === order.order_id ? updated : row));
              choose("Cancelled");
            } catch (error) { msg(String(error)); }
          }}>
            <label>Cancellation reason<input required maxLength={300} value={reason} onChange={event => explain(event.target.value)} /></label>
            <button type="submit">Cancel order</button>
          </form>}
        </article>)}
      </motion.div>}
    {feedback && <p role="status" className="commerce-feedback">{feedback}</p>}
  </section>;
}
