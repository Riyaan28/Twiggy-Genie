import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "./services/api";
import type { components } from "./types/types.gen";
type S = components["schemas"];
export function Preferences({token,onSaved}: {token:string;onSaved?:()=>void}) {
  const [profile,set] = useState<S["ProfileView"] | null>(null);
  const [feedback,msg] = useState("");
  useEffect(()=>{ api<{profile:S["ProfileView"]}>("/api/me/profile",token).then(r=>set(r.profile)).catch(e=>msg(String(e))); },[token]);
  return <section className="page"><h1>Food preferences</h1>{profile && <form onSubmit={async e=>{
    e.preventDefault();
    try { await api("/api/me/profile",token,{method:"PATCH",body:JSON.stringify({diet:profile.diet,city:profile.city,allergens:profile.allergens})}); msg("Preferences saved."); onSaved?.(); } catch(e){msg(String(e));}
  }}><label>City<select required value={profile.city || ""} onChange={e=>set({...profile,city:e.target.value as typeof profile.city})}><option disabled value="">Choose city</option>{["Pune","Mumbai","Delhi","Bengaluru","Chennai","Hyderabad"].map(c=><option key={c}>{c}</option>)}</select></label>
  <label>Diet<select required value={profile.diet || ""} onChange={e=>set({...profile,diet:e.target.value as typeof profile.diet})}><option disabled value="">Choose diet</option>{Object.entries({veg:"Vegetarian",nonveg:"Non-vegetarian",eggetarian:"Eggetarian",jain:"Jain"}).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>
  <fieldset><legend>Allergens to avoid</legend>{["dairy","gluten","soy","peanut","tree_nut","egg","shellfish"].map(a=><label className="check-label" key={a}><input type="checkbox" checked={profile.allergens.includes(a)} onChange={e=>set({...profile,allergens:e.target.checked?[...profile.allergens,a]:profile.allergens.filter(x=>x!==a)})}/>{a.replace("_"," ")}</label>)}</fieldset><button>Save preferences</button></form>}<p role="status">{feedback}</p></section>;
}
export function Checkout({token,group}: {token:string;group?:string}) {
  const [cart,set]=useState<S["CartView"] | null>(null);
  const [preview,review]=useState<S["PreviewView"] | null>(null);
  const [ack,check]=useState(false), [busy,wait]=useState(false), [error,msg]=useState("");
  const navigate=useNavigate();
  useEffect(()=>{if(!group) api<S["CartView"]>("/api/cart",token).then(set).catch(e=>msg(String(e)));},[token,group]);
  const base=group?"/api/groups/"+group:"/api/orders";
  async function submit(){
    wait(true);msg("");
    try {
      if(preview){await api(group?base+"/orders":base,token,{method:"POST",body:JSON.stringify({confirmation_id:preview.confirmation_id,high_value_ack:ack})});navigate("/orders");}
      else {const body=group?{expected_version:(await api<S["GroupView"]>(base,token)).version}:{};
        review(await api<S["PreviewView"]>(base+"/preview",token,{method:"POST",body:JSON.stringify(body)}));check(false);}
    } catch(e){msg(String(e));review(null);} finally{wait(false);}
  }
  const view=preview||cart;
  return <section className="page"><h2>{preview?"Review order":group?"Group checkout":"Your cart"}</h2>{view && <article><h3>{preview?.restaurant.name || cart?.restaurant_name}</h3>{view.items?.map(i=><p key={i.dish_id}>{i.name} · {i.quantity} × ₹{i.unit_price} <strong>₹{i.line_total}</strong></p>)}<h3>Total ₹{view.total}</h3>{view.eta_minutes && <p>Estimated delivery {view.eta_minutes} min</p>}</article>}
  {preview?.requires_high_value_ack && <label><input type="checkbox" checked={ack} onChange={e=>check(e.target.checked)}/>I confirm the total of ₹{preview.total}</label>}
  {group||view?.items?.length?<button className="primary" disabled={busy || (!!preview?.requires_high_value_ack&&!ack)} onClick={()=>void submit()}>{preview?"Confirm and place order":"Review order"}</button>:cart && <Link to="/restaurants">Find a meal</Link>}<p role="alert">{error}</p></section>;
}

