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
    try { await api("/api/me/profile",token,{method:"PATCH",body:JSON.stringify({diet:profile.diet,city:profile.city,allergens:profile.allergens,address_text:profile.address?.line1 || null,default_budget:profile.default_budget})}); msg("Preferences saved."); onSaved?.(); } catch(e){msg(String(e));}
  }}><label>City<select required value={profile.city || ""} onChange={e=>set({...profile,city:e.target.value as typeof profile.city})}><option disabled value="">Choose city</option>{["Pune","Mumbai","Delhi","Bengaluru","Chennai","Hyderabad"].map(c=><option key={c}>{c}</option>)}</select></label>
  <label>Diet<select required value={profile.diet || ""} onChange={e=>set({...profile,diet:e.target.value as typeof profile.diet})}><option disabled value="">Choose diet</option>{Object.entries({veg:"Vegetarian",nonveg:"Non-vegetarian",eggetarian:"Eggetarian",jain:"Jain"}).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>
  <label>Delivery address<input maxLength={300} value={profile.address?.line1 || ""} onChange={e=>set({...profile,address:{line1:e.target.value,city:profile.city,lat:profile.address?.lat??null,lng:profile.address?.lng??null}})} /></label><label>Default budget<input type="number" min="50" max="20000" value={profile.default_budget??500} onChange={e=>set({...profile,default_budget:Number(e.target.value)})} /></label><fieldset><legend>Allergens to avoid</legend>{["dairy","gluten","soy","peanut","tree_nut","egg","shellfish"].map(a=><label className="check-label" key={a}><input type="checkbox" checked={profile.allergens.includes(a)} onChange={e=>set({...profile,allergens:e.target.checked?[...profile.allergens,a]:profile.allergens.filter(x=>x!==a)})}/>{a.replace("_"," ")}</label>)}</fieldset><button>Save preferences</button></form>}<p role="status">{feedback}</p></section>;
}
export function Checkout({token,group}: {token:string;group?:string}) {
  const [cart,set]=useState<S["CartView"] | null>(null);
  const [preview,review]=useState<S["PreviewView"] | null>(null);
  const [now,setNow]=useState(Date.now());
  useEffect(()=>{const timer=setInterval(()=>setNow(Date.now()),1000);return ()=>clearInterval(timer);},[]);
  const [ack,check]=useState(false), [busy,wait]=useState(false), [error,msg]=useState("");
  const navigate=useNavigate();
  useEffect(()=>{if(!group) api<S["CartView"]>("/api/cart",token).then(set).catch(e=>msg(String(e)));},[token,group]);
  const base=group?"/api/groups/"+group:"/api/orders";
  async function quantity(dish_id:string,value:number){
    try {set(await api<S["CartView"]>("/api/cart/items",token,{method:"POST",body:JSON.stringify({dish_id,quantity:value,mode:"set"})}));review(null);check(false);} catch(cause){msg(String(cause));}
  }
  const expired=!!preview && Date.parse(preview.expires_at)<=now;
  async function submit(){
    wait(true);msg("");
    try {
      if(preview && !expired){await api(group?base+"/orders":base,token,{method:"POST",body:JSON.stringify({confirmation_id:preview.confirmation_id,high_value_ack:ack})});navigate("/orders");}
      else {const body=group?{expected_version:(await api<S["GroupView"]>(base,token)).version}:{};
        review(await api<S["PreviewView"]>(base+"/preview",token,{method:"POST",body:JSON.stringify(body)}));check(false);}
    } catch(e){msg(String(e));review(null);} finally{wait(false);}
  }
  const view=preview||cart;
  const edits=!group && !preview && cart?.items;
  return <section className="page"><h2>{preview?"Review order":group?"Group checkout":"Your cart"}</h2>{view && <article><h3>{preview?.restaurant.name || cart?.restaurant_name}</h3>{view.items?.map(i=><p key={i.dish_id}>{i.name} · {i.quantity} × ₹{i.unit_price} <strong>₹{i.line_total}</strong></p>)}<h3>Total ₹{view.total}</h3>{view.eta_minutes && <p>Estimated delivery {view.eta_minutes} min</p>}</article>}
  {preview?.requires_high_value_ack && <label><input type="checkbox" checked={ack} onChange={e=>check(e.target.checked)}/>I confirm the total of ₹{preview.total}</label>}
  {edits && <div>{edits.map(item=><div key={item.dish_id}><label>{item.name} quantity<input type="number" min="1" max="20" value={item.quantity} onChange={e=>{const value=Number(e.target.value);if(value>=1&&value<=20)void quantity(item.dish_id,value);}} /></label><button onClick={()=>void quantity(item.dish_id,0)}>Remove {item.name}</button></div>)}<button onClick={()=>void api<{valid:boolean}>("/api/cart/validate",token,{method:"POST"}).then(result=>msg(result.valid?"Your cart is ready for review.":"Please review the items in your cart.")).catch(cause=>msg(String(cause)))}>Validate cart</button></div>}
  {preview && <p role="status">{expired?"Preview expired. Review your order again.":`Preview expires in ${Math.max(0,Math.ceil((Date.parse(preview.expires_at)-now)/1000))} seconds`}</p>}
  <Link to="/preferences">Edit delivery address and food preferences</Link>
  {group||view?.items?.length?<button className="primary" disabled={busy || (!!preview?.requires_high_value_ack&&!ack)} onClick={()=>void submit()}>{preview?"Confirm and place order":"Review order"}</button>:cart && <Link to="/restaurants">Find a meal</Link>}<p role="alert">{error}</p></section>;
}

