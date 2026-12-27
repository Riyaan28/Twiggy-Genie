import { ArrowRight, Check, Clipboard, Link2, Minus, Plus, Search, Trash2, UsersRound } from "lucide-react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../services/api";
import type { components } from "../types/types.gen";
import { BrandMark } from "./BrandMark";
import { CommerceLoading, CommerceNotice, money, StatusBadge } from "./CommerceUI";
import "../styles/home-group.css";

type Group = components["schemas"]["GroupView"];
type GroupSnapshot = {
  status: string; order_status?: string | null; participants: string[];
  item_count: number; total: number; expires_at?: string;
};
type GuestDish = { id: string; name: string; price: number; allergens: string[]; veg_type: string };
const dietNames: Record<string, string> = { veg: "Vegetarian", egg: "Eggetarian", nonveg: "Non-vegetarian" };

export function GroupLanding() {
  const navigate = useNavigate();
  const [invite, setInvite] = useState("");
  const [error, setError] = useState("");
  return <section className="page group-page">
    <div className="group-hero"><UsersRound size={34} aria-hidden="true" /><div>
      <h1>Order together</h1><p>One menu, one shared order. Everyone picks what they want.</p>
    </div></div>
    <div className="group-grid">
      <article className="commerce-panel">
        <h2>Start a group order</h2><p>Pick a restaurant and choose <strong>Order with friends</strong> on its menu. Then share your invite link.</p>
        <Link className="primary action-link" to="/restaurants">Choose a restaurant <ArrowRight size={16} aria-hidden="true" /></Link>
      </article>
      <article className="commerce-panel">
        <h2>Join an existing group</h2><p>Paste the invite link from your host.</p>
        <form className="group-form" onSubmit={event => {
          event.preventDefault();
          const parts = invite.trim().split("/").filter(Boolean);
          const code = parts.at(-1) ?? "";
          if ((parts.length !== 1 && parts.at(-2) !== "group") || !/^[A-Za-z0-9_-]{40,100}$/.test(code)) {
            setError("Enter the Twiggy group invite link or its invite code.");
            return;
          }
          navigate("/group/" + code);
        }}>
          <label>Invite link<input required value={invite} onChange={event => { setInvite(event.target.value); setError(""); }} /></label>
          <button type="submit"><Link2 size={16} aria-hidden="true" /> Open invite</button>
          {error && <p role="alert">{error}</p>}
        </form>
      </article>
    </div>
  </section>;
}

function QuantityButtons({ name, quantity, disabled, change }: {
  name: string; quantity: number; disabled: boolean; change: (value: number) => void;
}) {
  return <div className="group-quantity">
    <button type="button" disabled={disabled || quantity <= 1} aria-label={"Decrease " + name} onClick={() => change(quantity - 1)}><Minus size={16} aria-hidden="true" /></button>
    <output aria-label={name + " quantity"}>{quantity}</output>
    <button type="button" disabled={disabled || quantity >= 20} aria-label={"Increase " + name} onClick={() => change(quantity + 1)}><Plus size={16} aria-hidden="true" /></button>
    <button type="button" disabled={disabled} aria-label={"Remove " + name} onClick={() => change(0)}><Trash2 size={16} aria-hidden="true" /></button>
  </div>;
}

export function GroupHost({ token, id, invite, secret }: { token: string; id: string; invite: string; secret: string }) {
  const reduce = useReducedMotion();
  const [group, setGroup] = useState<Group | null>(null);
  const [error, setError] = useState("");
  const [feedback, setFeedback] = useState("");
  const [busy, setBusy] = useState(false);
  const [revision, refresh] = useState(0);
  const link = location.origin + "/group/" + invite;
  useEffect(() => {
    const controller = new AbortController();
    const load = () => void api<Group>("/api/groups/" + id, token, { signal: controller.signal })
      .then(result => {
        if (!controller.signal.aborted) {
          setGroup(current => current && current.version > result.version ? current : result);
          setError("");
        }
      })
      .catch(cause => { if (!controller.signal.aborted) setError(String(cause)); });
    load();
    const timer = window.setInterval(load, 2500);
    return () => { controller.abort(); window.clearInterval(timer); };
  }, [id, token, revision]);
  async function change(dishId: string, quantity: number) {
    setBusy(true);
    setFeedback("");
    try {
      await api("/api/g/" + invite + "/items", "", {
        method: "POST", headers: { "X-Participant-Secret": secret },
        body: JSON.stringify({ dish_id: dishId, quantity, mode: "set", expected_version: group?.version }),
      });
      setFeedback(quantity ? "Quantity updated." : "Item removed.");
    } catch (cause) { setFeedback(String(cause)); }
    finally { setBusy(false); refresh(value => value + 1); }
  }
  async function copy() {
    try { await navigator.clipboard.writeText(link); setFeedback("Invite link copied."); }
    catch { setFeedback("Select the invite link and copy it to share."); }
  }
  return <section className="group-session" aria-label="Group order">
    <div className="group-session-heading"><div><h2>{group?.restaurant.name ? group.restaurant.name + " group order" : "Group order"}</h2>
      {group && <p>Hosted by {group.participants.find(person => person.is_host)?.display_name ?? "you"}</p>}</div>
      {group && <StatusBadge status={group.status} />}
    </div>
    <div className="group-share">
      <label>Share this group link<input readOnly value={link} onFocus={event => event.target.select()} /></label>
      <button type="button" onClick={() => void copy()}><Clipboard size={17} aria-hidden="true" /> Copy link</button>
    </div>
    {feedback && <p role="status">{feedback}</p>}
    {error && <p role="alert">{error} <button onClick={() => refresh(value => value + 1)}>Refresh</button></p>}
    {!group && !error && <CommerceLoading label="Loading group order" />}
    {group && <>
      <div className="group-total"><span>{group.participants.length} {group.participants.length === 1 ? "participant" : "participants"}</span><strong>Shared total {money(group.total)}</strong></div>
      <div className="group-grid"><AnimatePresence initial={false}>
        {group.participants.map(person => <motion.article className="group-person" key={person.participant_id}
          layout={reduce ? false : "position"} initial={reduce ? false : { opacity: 0 }} animate={{ opacity: 1 }}
          exit={reduce ? undefined : { opacity: 0 }} transition={{ duration: .18 }}>
          <div className="group-session-heading"><h3>{person.display_name}</h3>{person.is_host && <span className="group-tag">Host</span>}</div>
          {person.checked && <p className="group-checked"><Check size={16} aria-hidden="true" /> Selection checked</p>}
          {!person.items.length && <p>No dishes selected yet.</p>}
          <ul className="group-lines">{person.items.map(item => <li key={item.dish_id}>
            <span>{item.quantity} × {item.name}</span><strong>{money(item.line_total)}</strong>
            {person.is_host && <QuantityButtons name={item.name} quantity={item.quantity}
              disabled={busy || group.status !== "OPEN"} change={value => void change(item.dish_id, value)} />}
          </li>)}</ul>
          <div className="group-total"><span>Subtotal</span><strong>{money(person.subtotal)}</strong></div>
        </motion.article>)}
      </AnimatePresence></div>
    </>}
  </section>;
}

export function GuestGroup() {
  const { invite = "" } = useParams();
  const [name, setName] = useState("");
  const [diet, setDiet] = useState("");
  const [allergens, setAllergens] = useState("");
  const [secret, setSecret] = useState(() => sessionStorage.getItem("group:" + invite) || "");
  const [picks, setPicks] = useState<Record<string, number>>(() => {
    try { return JSON.parse(sessionStorage.getItem("group-picks:" + invite) || "{}"); } catch { return {}; }
  });
  const [status, setStatus] = useState<GroupSnapshot | null>(null);
  const [dishes, setDishes] = useState<GuestDish[]>([]);
  const [menuLoading, setMenuLoading] = useState(true);
  const [menuError, setMenuError] = useState("");
  const [liveError, setLiveError] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [query, setQuery] = useState("");
  const [notice, setNotice] = useState("");
  const [retry, setRetry] = useState(0);
  const reduce = useReducedMotion();

  useEffect(() => {
    const controller = new AbortController();
    api<{ dishes: GuestDish[] }>("/api/g/" + invite + "/menu", "", { signal: controller.signal })
      .then(data => { if (!controller.signal.aborted) { setDishes(data.dishes); setMenuError(""); } })
      .catch(cause => { if (!controller.signal.aborted) setMenuError(String(cause)); })
      .finally(() => { if (!controller.signal.aborted) setMenuLoading(false); });
    const events = new EventSource("/api/g/" + encodeURIComponent(invite) + "/events");
    for (const eventName of ["group_updated", "group_locked", "group_ordered", "group_cancelled", "tick", "done"]) {
      events.addEventListener(eventName, event => {
        setStatus(JSON.parse((event as MessageEvent).data));
        setLiveError("");
        if (eventName === "done") events.close();
      });
    }
    events.onerror = () => setLiveError("Live group updates are temporarily unavailable.");
    return () => { controller.abort(); events.close(); };
  }, [invite, retry]);

  async function join() {
    setBusy(true);
    setError("");
    try {
      const joined = await api<components["schemas"]["GroupJoinView"]>("/api/g/" + invite + "/join", "", {
        method: "POST", body: JSON.stringify({ display_name: name, diet: diet || null, allergens: allergens.split(",").map(value => value.trim()).filter(Boolean) }),
      });
      sessionStorage.setItem("group:" + invite, joined.participant_secret);
      setSecret(joined.participant_secret);
      setNotice("You’ve joined the group.");
    } catch (cause) { setError(String(cause)); }
    finally { setBusy(false); }
  }

  async function change(dish: GuestDish, quantity: number, mode: "add" | "set") {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await api("/api/g/" + invite + "/items", "", {
        method: "POST", headers: { "X-Participant-Secret": secret }, body: JSON.stringify({ dish_id: dish.id, quantity, mode }),
      });
      const updated = { ...picks, [dish.id]: mode === "add" ? (picks[dish.id] ?? 0) + quantity : quantity };
      try { sessionStorage.setItem("group-picks:" + invite, JSON.stringify(updated)); } catch { /* state is still available */ }
      setPicks(updated);
      setNotice(mode === "add" ? dish.name + " added." : quantity ? "Quantity updated." : "Item removed.");
    } catch (cause) { setError(String(cause)); }
    finally { setBusy(false); }
  }

  const matches = dishes.filter(dish => dish.name.toLowerCase().includes(query.trim().toLowerCase()));
  const ownDishes = dishes.filter(dish => picks[dish.id] > 0);
  return <main className="shell"><section className="page group-page">
    <Link className="brand group-guest-brand" to="/"><BrandMark /> Twiggy</Link>
    <div className="group-hero"><UsersRound size={34} aria-hidden="true" /><div>
      <h1>{secret ? "Your group order" : "Join a group order"}</h1>
      <p>Pick your dishes from the shared menu. Your host reviews and places the order.</p>
    </div>{status && <StatusBadge status={status.order_status || status.status} />}</div>
    {status && <section className="group-overview" aria-label="Live group summary" aria-live="polite">
      <div className="group-total"><span>{status.participants.length} participants · {status.item_count} items</span><strong>{money(status.total)} group total</strong></div>
      <ul className="group-participant-list"><AnimatePresence initial={false}>{status.participants.map((person, index) =>
        <motion.li key={person + index} initial={reduce ? false : { opacity: 0 }} animate={{ opacity: 1 }}>{person}</motion.li>)}</AnimatePresence></ul>
    </section>}
    {liveError && !menuError && <p role="status">{liveError}</p>}
    {menuError ? <CommerceNotice title="Invite could not be opened" error><p>{menuError}</p>
      <button type="button" onClick={() => { setMenuError(""); setMenuLoading(true); setRetry(value => value + 1); }}>Try again</button>
    </CommerceNotice> : menuLoading ? <CommerceLoading label="Loading group menu" /> : !secret ? (
      <article className="commerce-panel group-join">
        <h2>Your details</h2>
        <form className="group-form" onSubmit={event => { event.preventDefault(); void join(); }}>
          <label>Your name<input required maxLength={40} value={name} onChange={event => setName(event.target.value)} /></label>
          <label>Diet<select value={diet} onChange={event => setDiet(event.target.value)}><option value="">No preference</option>
            <option value="veg">Vegetarian</option><option value="eggetarian">Egg</option><option value="nonveg">Non vegetarian</option><option value="jain">Jain</option>
          </select></label>
          <label>Allergens, comma separated<input value={allergens} onChange={event => setAllergens(event.target.value)} /></label>
          <button className="primary" type="submit" disabled={busy || !name.trim() || (status !== null && status.status !== "OPEN")}>{busy ? "Joining…" : "Join order"}</button>
        </form>
      </article>
    ) : <div className="group-menu-layout">
      <section>
        <div className="home-section-head"><h2>Shared menu</h2></div>
        <label className="group-search"><Search size={17} aria-hidden="true" /><input aria-label="Search group menu" type="search" maxLength={60} value={query} onChange={event => setQuery(event.target.value)} /></label>
        {!matches.length && <CommerceNotice title="No matching dishes" />}
        <div className="group-grid">{matches.map(dish => <article className="group-menu-card" key={dish.id}>
          <h3>{dish.name}</h3><p>{money(dish.price)} · {dietNames[dish.veg_type] ?? dish.veg_type}</p>
          <small>{dish.allergens.length ? "Allergens: " + dish.allergens.join(", ") : "No declared allergens"}</small>
          <button type="button" disabled={busy || status?.status !== "OPEN"} onClick={() => void change(dish, 1, "add")}><Plus size={16} aria-hidden="true" /> Add to group</button>
        </article>)}</div>
      </section>
      <aside className="commerce-panel group-own" aria-label="Your selections">
        <h2>Your selections</h2><p>Changes made in this browser.</p>
        {!ownDishes.length && <p>Choose something from the shared menu.</p>}
        <ul className="group-lines">{ownDishes.map(dish => <li key={dish.id}>
          <strong>{dish.name}</strong><span>{money(dish.price * picks[dish.id])}</span>
          <QuantityButtons name={dish.name} quantity={picks[dish.id]} disabled={busy || status?.status !== "OPEN"}
            change={value => void change(dish, value, "set")} />
        </li>)}</ul>
      </aside>
    </div>}
    {notice && <p className="group-feedback" role="status">{notice}</p>}
    {error && <p className="group-feedback" role="alert">{error}</p>}
  </section></main>;
}
