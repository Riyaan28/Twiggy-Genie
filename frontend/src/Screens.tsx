import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "./services/api";
import type { components } from "./types/types.gen";

export function Home() {
  return <section className="page"><h1>Your next meal starts here</h1><p>Find dishes that suit your food preferences, or ask Genie to help you choose.</p><div className="cards"><article><h2>Ask Genie</h2><p>Describe a craving, budget, or occasion.</p><Link to="/genie">Start a conversation</Link></article><article><h2>Browse restaurants</h2><p>Explore menus and start an order with friends.</p><Link to="/restaurants">Find a restaurant</Link></article><article><h2>Your orders</h2><Link to="/orders">Track and manage orders</Link></article></div></section>;
}

export function Settings({token}:{token:string}) {
  const [notice,setNotice]=useState("");
  return <section className="page"><h1>Settings</h1><p><Link to="/preferences">Food preferences and delivery address</Link></p><h2>Recommendation memory</h2><p>Clear preferences learned from your order history.</p><button onClick={()=>void api("/api/me/preferences",token,{method:"DELETE"}).then(()=>setNotice("Recommendation memory cleared.")).catch(error=>setNotice(String(error)))}>Clear learned preferences</button><p role="status">{notice}</p></section>;
}

export function OrderDetail({token}:{token:string}) {
  const {id}=useParams();
  const [order,setOrder]=useState<components["schemas"]["OrderView"]|null>(null);
  const [error,setError]=useState("");
  useEffect(()=>{const controller=new AbortController(); const refresh=()=>void api<components["schemas"]["OrderView"]>("/api/orders/"+id,token,{signal:controller.signal}).then(setOrder).catch(cause=>{if(!controller.signal.aborted)setError(String(cause));});refresh();const timer=setInterval(refresh,5000);return ()=>{controller.abort();clearInterval(timer);};},[id,token]);
  return <section className="page"><Link to="/orders">Back to orders</Link><h1>{order?.order_no || "Order details"}</h1>{order && <><h2>{order.restaurant.name}</h2><p>{order.status} · ₹{order.total}</p>{order.items.map(item=><p key={item.dish_id}>{item.quantity} × {item.name} · ₹{item.line_total}</p>)}<h2>Tracking history</h2><ol>{order.history.map(entry=><li key={entry.at}>{entry.status} · {new Date(entry.at).toLocaleString()}</li>)}</ol></>}<p role="alert">{error}</p></section>;
}

export function EvaluationConsole({token}:{token:string}) {
  const [result,setResult]=useState("");
  return <section className="page"><h1>Development evaluation</h1><p>Inspect the current user's suggestion response.</p><button onClick={()=>void api("/api/suggestions",token).then(value=>setResult(JSON.stringify(value,null,2))).catch(error=>setResult(String(error)))}>Evaluate suggestions</button><pre>{result}</pre></section>;
}
