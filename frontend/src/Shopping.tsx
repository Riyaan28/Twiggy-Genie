import { ArrowRight, Clock, MapPin, Minus, Plus, Trash2 } from "lucide-react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { CommerceLoading, CommerceNotice, money } from "./components/CommerceUI";
import { pollWhileVisible, RestaurantStatus } from "./components/LiveTiming";
import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "./services/api";
import type { components } from "./types/types.gen";
type S = components["schemas"];
export { Preferences } from "./components/Preferences";
export function Checkout({token,group,restaurantId}: {token:string;group?:string;restaurantId?:string}) {
  const reduce = useReducedMotion();
  const [loadError, setLoadError] = useState("");
  const [retry, setRetry] = useState(0);
  const [editing, setEditing] = useState(false);
  const [notice, setNotice] = useState("");
  const [cart,set]=useState<S["CartView"] | null>(null);
  const [preview,review]=useState<S["PreviewView"] | null>(null);
  const [now,setNow]=useState(Date.now);
  useEffect(() => {
    if (!preview) return;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [preview]);
  const [ack,check]=useState(false), [busy,wait]=useState(false), [error,msg]=useState("");
  const navigate=useNavigate();
  useEffect(() => {
    if (group) return;
    const controller = new AbortController();
    api<S["CartView"]>("/api/cart", token, { signal: controller.signal })
      .then(result => { if (!controller.signal.aborted) { set(result); setLoadError(""); } })
      .catch(cause => { if (!controller.signal.aborted) setLoadError(String(cause)); });
    return () => controller.abort();
  }, [token, group, retry]);
  const [delivery, setDelivery] = useState({ address_text: "", lat: "", lng: "", city: "" });
  const [deliveryConfirmed, confirmDelivery] = useState(false);
  useEffect(() => {
    if (!group) return;
    const controller = new AbortController();
    api<S["MeResponse"]>("/api/me", token, { signal: controller.signal }).then(me => {
      if (!controller.signal.aborted) setDelivery({
        address_text: me.profile.address?.line1 ?? "", city: me.profile.city ?? "",
        lat: me.profile.address?.lat == null ? "" : String(me.profile.address?.lat),
        lng: me.profile.address?.lng == null ? "" : String(me.profile.address?.lng),
      });
    }).catch(cause => { if (!controller.signal.aborted) msg(String(cause)); });
    return () => controller.abort();
  }, [group, token]);
  const validDelivery = delivery.address_text.trim().length >= 5 && !!delivery.city &&
    delivery.lat.trim() !== "" && delivery.lng.trim() !== "" &&
    Number.isFinite(Number(delivery.lat)) && Number.isFinite(Number(delivery.lng)) &&
    Math.abs(Number(delivery.lat)) <= 90 && Math.abs(Number(delivery.lng)) <= 180;
  const base=group?"/api/groups/"+group:"/api/orders";
  async function quantity(dish_id:string,value:number){
    setEditing(true);
    setNotice("");
    msg("");
    try {set(await api<S["CartView"]>("/api/cart/items",token,{method:"POST",body:JSON.stringify({dish_id,quantity:value,mode:"set"})}));review(null);check(false);} catch(cause){msg(String(cause));} finally {setEditing(false);}
  }
  const expired=!!preview && Date.parse(preview.expires_at)<=now;
  async function submit(){
    wait(true);msg("");
    try {
      if(preview && Date.parse(preview.expires_at)>Date.now()){await api(group?base+"/orders":base,token,{method:"POST",body:JSON.stringify({confirmation_id:preview.confirmation_id,high_value_ack:ack})});navigate("/orders");}
      else {
        if (group) {
          if (!validDelivery || !deliveryConfirmed) throw new Error("Provide and confirm a valid delivery location.");
          await api("/api/me/profile", token, { method: "PATCH", body: JSON.stringify({
            address_text: delivery.address_text.trim(), city: delivery.city,
            lat: Number(delivery.lat), lng: Number(delivery.lng),
          }) });
        }
        const body=group?{expected_version:(await api<S["GroupView"]>(base,token)).version}:{};
        const next = await api<S["PreviewView"]>(base+"/preview",token,{method:"POST",body:JSON.stringify(body)});
        setNow(Date.now());review(next);check(false);}
    } catch(e){msg(String(e));review(null);} finally{wait(false);}
  }
  const view=preview||cart;
  const rid = preview?.restaurant.id ?? cart?.restaurant_id ?? restaurantId;
  const [venue, setVenue] = useState<S["RestaurantView"] | null>(null);
  useEffect(() => {
    if (!rid) return;
    const controller = new AbortController();
    const stop = pollWhileVisible(() => api<S["RestaurantView"]>(
      "/api/restaurants/" + encodeURIComponent(rid), token, { signal: controller.signal },
    ).then(value => { if (!controller.signal.aborted) setVenue(value); })
      .catch(() => { /* The server still validates checkout. */ }), 15000);
    return () => { stop(); controller.abort(); };
  }, [rid, token]);
  const closed = venue?.id === rid
    ? venue?.is_open === false
    : view?.warnings?.includes("RESTAURANT_NOW_CLOSED");
  const edits = !group && !preview;
  const items = view?.items ?? [];
  return <section className="page commerce-page">
    <div className="commerce-heading">{group ? <h2>{preview ? "Review order" : "Group checkout"}</h2>
      : <h1>{preview ? "Review order" : "Your cart"}</h1>}
      {!group && <Link to="/restaurants">Continue browsing <ArrowRight size={16} aria-hidden="true" /></Link>}
    </div>
    {!group && !cart && (loadError
      ? <CommerceNotice title="We couldn’t load your cart" error><p>{loadError}</p><button onClick={() => { setLoadError(""); setRetry(value => value + 1); }}>Try again</button></CommerceNotice>
      : <CommerceLoading label="Loading cart" />)}
    {cart && !items.length && !group && (
      <CommerceNotice title="Your cart is empty">
        <p>Find a dish you like to start your order.</p>
        <Link className="primary action-link" to="/restaurants">Find a meal <ArrowRight size={16} aria-hidden="true" /></Link>
      </CommerceNotice>
    )}
    {(group || items.length > 0) && <div className="cart-grid">
      <div className="cart-items">
        {view && <><div className="cart-item-heading"><h2>{preview?.restaurant.name || cart?.restaurant_name}</h2><small>Illustrative thumbnails</small></div>
          <AnimatePresence initial={false}>
            {items.map(item => <motion.article className="cart-line" key={item.dish_id}
              layout={reduce ? false : "position"}
              initial={reduce ? false : { opacity: 0, x: -5 }}
              animate={{ opacity: 1, x: 0 }}
              exit={reduce ? undefined : { opacity: 0, x: 5 }}
              transition={{ duration: reduce ? 0 : 0.16 }}>
              <div className="cart-thumbnail" aria-hidden="true" />
              <div className="cart-line-copy">
                <h3>{item.name}</h3>
                <p>{money(item.unit_price)} each{item.spice_level == null ? "" : " · Spice " + item.spice_level + "/5"}</p>
                {!edits && <p>Quantity {item.quantity}</p>}
              </div>
              <motion.strong key={item.line_total} initial={reduce ? false : { opacity: .55 }} animate={{ opacity: 1 }}>{money(item.line_total)}</motion.strong>
              {edits && <div className="cart-line-controls">
                <div className="quantity-control">
                  <button type="button" aria-label={"Decrease " + item.name} disabled={editing || busy || item.quantity <= 1} onClick={() => void quantity(item.dish_id, item.quantity - 1)}><Minus size={16} aria-hidden="true" /></button>
                  <input type="number" min="1" max="20" aria-label={item.name + " quantity"} value={item.quantity} disabled={editing || busy}
                    onChange={event => { const value = Number(event.target.value); if (value >= 1 && value <= 20) void quantity(item.dish_id, value); }} />
                  <button type="button" aria-label={"Increase " + item.name} disabled={editing || busy || item.quantity >= 20} onClick={() => void quantity(item.dish_id, item.quantity + 1)}><Plus size={16} aria-hidden="true" /></button>
                </div>
                <button type="button" className="cart-remove" aria-label={"Remove " + item.name} disabled={editing || busy} onClick={() => void quantity(item.dish_id, 0)}><Trash2 size={17} aria-hidden="true" /></button>
              </div>}
            </motion.article>)}
          </AnimatePresence>
        </>}
        {edits && items.length > 0 && <button type="button" disabled={editing || busy} onClick={() => {
          msg(""); setNotice("");
          void api<{valid:boolean}>("/api/cart/validate",token,{method:"POST"})
            .then(result=>setNotice(result.valid ? "Your cart is ready for review." : "Please review the items in your cart."))
            .catch(cause=>msg(String(cause)));
        }}>Validate cart</button>}
      </div>
      <motion.aside className="commerce-panel cart-summary" key={preview ? "preview" : "cart"}
        initial={reduce ? false : { opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: .16 }}>
        <h2>Order summary</h2>
        {view && <dl>
          <div><dt>Items</dt><dd>{items.reduce((sum, item) => sum + item.quantity, 0)}</dd></div>
          {view.budget_cap != null && <div><dt>Budget</dt><dd>{money(view.budget_cap)}</dd></div>}
          <div className="cart-total"><dt>Total</dt><dd>{money(view.total)}</dd></div>
        </dl>}
        {view?.eta_minutes != null && <p><Clock size={16} aria-hidden="true" /> Estimated delivery: {view.eta_minutes} min</p>}
        {preview && <p><MapPin size={16} aria-hidden="true" /> {preview.delivery.city}</p>}
        {group && !preview && <fieldset disabled={busy}>
          <legend>Delivery location</legend>
          {(["address_text", "city", "lat", "lng"] as const).map(field => <label key={field}>
            {{address_text: "Delivery address", city: "Delivery city", lat: "Latitude", lng: "Longitude"}[field]}
            <input required value={delivery[field]} onChange={event => {
              setDelivery(current => ({...current, [field]: event.target.value})); confirmDelivery(false);
            }} />
          </label>)}
          <label><input type="checkbox" checked={deliveryConfirmed} disabled={!validDelivery}
            onChange={event => confirmDelivery(event.target.checked)} />I confirm this delivery location for the group</label>
        </fieldset>}
        {preview?.delivery.address_text && <p>{preview.delivery.address_text}</p>}
        <Link to="/preferences">Edit delivery address and food preferences</Link>
        {venue?.id === rid && venue && <RestaurantStatus availability={venue} />}
        {view?.warnings?.length ? <ul className="commerce-warnings">{view.warnings
          .filter(warning => warning !== "RESTAURANT_NOW_CLOSED" || closed)
          .map(warning => <li key={warning}>{warning === "RESTAURANT_NOW_CLOSED" ? "This restaurant is closed." : warning}</li>)}</ul> : null}
        {preview?.requires_high_value_ack && <label className="cart-ack"><input type="checkbox" checked={ack} onChange={event => check(event.target.checked)} />I confirm the total of {money(preview.total)}</label>}
        {preview && <p>{expired ? "Preview expired. Review your order again." : "Preview expires in " + Math.max(0, Math.ceil((Date.parse(preview.expires_at) - now) / 1000)) + " seconds"}</p>}
        <motion.button type="button" className="primary commerce-action" whileTap={{ opacity: .8 }}
          disabled={closed || busy || editing || (!!group && !preview && (!validDelivery || !deliveryConfirmed)) || (!!preview?.requires_high_value_ack && !ack)} onClick={() => void submit()}>
          {busy ? "Please wait…" : preview ? "Confirm and place order" : "Review order"} <ArrowRight size={18} aria-hidden="true" />
        </motion.button>
      </motion.aside>
    </div>}
    {notice && <p className="commerce-feedback" role="status">{notice}</p>}
    {error && <p className="commerce-feedback" role="alert">{error}</p>}
  </section>;
}
