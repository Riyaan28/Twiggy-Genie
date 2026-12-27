import { ArrowRight, Clipboard, Link2, Minus, Plus, Search, Trash2, UsersRound } from "lucide-react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { Checkout } from "../Shopping";
import { api, handleSessionExpiry } from "../services/api";
import type { components } from "../types/types.gen";
import { BrandMark } from "./BrandMark";
import { CommerceLoading, CommerceNotice, money, StatusBadge } from "./CommerceUI";
import { pollWhileVisible, RestaurantStatus } from "./LiveTiming";
import "../styles/home-group.css";

type S = components["schemas"];
type Group = S["GroupSharedCart"];
type GroupSnapshot = {
  status: string; order_status?: string | null; participants: string[];
  item_count: number; total: number; expires_at?: string;
};
type GuestDish = { id: string; name: string; price: number; allergens: string[]; veg_type: string; eligible?: boolean };
const dietNames: Record<string, string> = { veg: "Vegetarian", egg: "Eggetarian", nonveg: "Non-vegetarian" };

export function GroupLanding({ token }: { token: string }) {
  const navigate = useNavigate();
  const [invite, setInvite] = useState("");
  const [error, setError] = useState("");
  const [memberships, setMemberships] = useState<S["GroupMembership"][] | null>(null);
  const [loadError, setLoadError] = useState("");
  const [actionError, setActionError] = useState("");
  const [cancelingGroup, setCancelingGroup] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    api<S["GroupMembership"][]>("/api/groups", token, { signal: controller.signal })
      .then(setMemberships)
      .catch(cause => { if (!controller.signal.aborted) setLoadError(String(cause)); });
    return () => controller.abort();
  }, [token]);
  async function removeGroup(group: S["GroupMembership"]) {
    if (!window.confirm("Cancel this group order for everyone and remove it from Your groups?")) return;
    setCancelingGroup(group.group_id);
    setActionError("");
    try {
      await api(`/api/groups/${group.group_id}/cancel`, token, { method: "POST" });
      setMemberships(current => current?.filter(item => item.group_id !== group.group_id) ?? null);
    } catch (cause) { setActionError(String(cause)); }
    finally { setCancelingGroup(""); }
  }
  const visibleMemberships = memberships?.filter(group => group.status !== "CANCELLED");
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
    <section className="commerce-panel" aria-labelledby="my-groups">
      <h2 id="my-groups">Your groups</h2>
      {actionError && <p role="alert">{actionError}</p>}
      {loadError ? <p role="alert">{loadError}</p> : !memberships ? <CommerceLoading label="Loading your groups" />
        : !visibleMemberships?.length ? <p>Groups you create or join with this account appear here.</p>
        : <ul className="group-lines">{visibleMemberships.map(group => <li key={group.group_id}>
          <Link to={"/groups/" + group.group_id}>{group.restaurant.name}</Link>
          <span>{group.is_leader ? "Leader" : "Member"}</span><StatusBadge status={group.status} />
          {group.is_leader && ["OPEN", "LOCKED"].includes(group.status) &&
            <button type="button" disabled={cancelingGroup === group.group_id}
              aria-label={"Remove " + group.restaurant.name + " group"}
              onClick={() => void removeGroup(group)}>
              <Trash2 size={16} aria-hidden="true" />{cancelingGroup === group.group_id ? "Removing…" : "Remove group"}
            </button>}
        </li>)}</ul>}
    </section>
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

function useSharedCart(id: string, token: string) {
  const [cart, setCart] = useState<Group | null>(null);
  const [connection, setConnection] = useState<"connecting" | "live" | "reconnecting" | "ended">("connecting");
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    const path = `/api/groups/${id}/shared-cart/events`;
    let retryTimer: number | undefined;
    let eventId = "";
    let retryDelay = 500;
    async function connect() {
      try {
        const response = await fetch(path, {
          signal: controller.signal,
          headers: {
            Authorization: "Bearer " + token,
            Accept: "text/event-stream",
            ...(eventId ? { "Last-Event-ID": eventId } : {}),
          },
        });
        if (!response.ok || !response.body) {
          if ([400, 401, 403, 404, 422].includes(response.status)) {
            handleSessionExpiry(response.status, token);
            setCart(null);
            setConnection("ended");
            setError("This shared cart is unavailable for your account.");
            return;
          }
          throw new Error("Could not connect to the shared cart.");
        }
        const reader = response.body.getReader();
        const decoder = new TextDecoder();
        let buffer = "";
        try {
          while (!controller.signal.aborted) {
            const chunk = await reader.read();
            if (chunk.done) break;
            buffer += decoder.decode(chunk.value, { stream: true });
            const frames = buffer.split("\n\n");
            buffer = frames.pop() ?? "";
            for (const frame of frames) {
              const event = frame.match(/^event: (.+)$/m)?.[1];
              if (event === "shared_cart") {
                const payload = frame.match(/^data: (.+)$/m)?.[1];
                if (!payload) continue;
                const next = JSON.parse(payload) as Group;
                eventId = frame.match(/^id: (.+)$/m)?.[1] ?? eventId;
                setCart(current => current && current.version > next.version ? current : next);
                setConnection("live");
                retryDelay = 500;
              } else if (event === "done" || event === "access_lost") {
                setConnection("ended");
                if (event === "access_lost") {
                  if (frame.includes('"UNAUTHENTICATED"')) handleSessionExpiry(401, token);
                  setCart(null);
                  setError("Access to this shared cart has ended.");
                }
                return;
              }
            }
          }
        } finally {
          await reader.cancel().catch(() => {});
          reader.releaseLock();
        }
      } catch {
        // Retry transient connection failures and replace the cart with a server snapshot.
      }
      if (!controller.signal.aborted) {
        setConnection("reconnecting");
        retryTimer = window.setTimeout(() => void connect(), retryDelay);
        retryDelay = Math.min(retryDelay * 2, 10000);
      }
    }
    void connect();
    return () => {
      controller.abort();
      window.clearTimeout(retryTimer);
    };
  }, [id, token]);
  return { cart, connection, error };
}

export function SharedGroup({ token }: { token: string }) {
  const { groupId = "" } = useParams();
  return <GroupCartPage key={groupId} id={groupId} token={token} />;
}

function GroupCartPage({ id, token }: { id: string; token: string }) {
  const { cart, connection, error } = useSharedCart(id, token);
  const reduce = useReducedMotion();
  const { state } = useLocation();
  const [menu, setMenu] = useState<S["MenuView"] | null>(null);
  const [menuError, setMenuError] = useState("");
  const [feedback, setFeedback] = useState("");
  const [actionError, setActionError] = useState("");
  const [busy, setBusy] = useState(false);
  const [query, setQuery] = useState("");
  const [waitingVersion, setWaitingVersion] = useState(-1);
  const pending = useRef(false);
  const restaurantId = cart?.restaurant.id;
  const canEdit = cart?.status === "OPEN" || cart?.status === "LOCKED";
  const canMutate = canEdit && !busy && connection === "live" &&
    (cart?.version ?? -1) >= waitingVersion;
  const leader = cart?.participants.some(person => person.is_host && person.participant_id === cart.viewer_participant_id);
  const invitePathFromState: unknown = state?.invitePath;
  const [savedInvitePath, setSavedInvitePath] = useState(() => {
    const saved = sessionStorage.getItem("group-invite:" + id);
    return saved && /^\/group\/[A-Za-z0-9_-]{40,100}$/.test(saved) ? saved : "";
  });
  useEffect(() => {
    if (typeof invitePathFromState !== "string" || !/^\/group\/[A-Za-z0-9_-]{40,100}$/.test(invitePathFromState)) return;
    sessionStorage.setItem("group-invite:" + id, invitePathFromState);
    setSavedInvitePath(invitePathFromState);
  }, [id, invitePathFromState]);
  const invitePath = typeof invitePathFromState === "string" &&
    /^\/group\/[A-Za-z0-9_-]{40,100}$/.test(invitePathFromState) ? invitePathFromState : savedInvitePath;
  const link = leader && invitePath ? window.location.origin + invitePath : "";

  useEffect(() => {
    if (!restaurantId || !canEdit) return;
    const controller = new AbortController();
    const stop = pollWhileVisible(() => api<S["MenuView"]>(
      `/api/restaurants/${restaurantId}/menu`, token, { signal: controller.signal },
    ).then(value => {
      if (!controller.signal.aborted) {
        setMenu(value);
        setMenuError("");
      }
    }).catch(cause => {
      if (!controller.signal.aborted) setMenuError(String(cause));
    }), 15000);
    return () => { stop(); controller.abort(); };
  }, [restaurantId, canEdit, token]);

  async function change(dishId: string, quantity: number, mode: "add" | "set") {
    if (!cart || !canMutate || pending.current) return;
    pending.current = true;
    setBusy(true);
    setFeedback("");
    setActionError("");
    try {
      await api(`/api/groups/${id}/items`, token, {
        method: "POST",
        body: JSON.stringify({
          dish_id: dishId, quantity, mode, expected_version: cart.version,
          operation_id: crypto.randomUUID(),
        }),
      });
      setWaitingVersion(cart.version + 1);
      setFeedback(mode === "add" ? "Added to your group cart." : quantity ? "Quantity updated." : "Item removed.");
    } catch (cause) { setActionError(String(cause)); }
    finally { pending.current = false; setBusy(false); }
  }

  async function copy() {
    try { await navigator.clipboard.writeText(link); setFeedback("Invite link copied."); }
    catch { setFeedback("Select the invite link and copy it to share."); }
  }

  const dishes = menu?.dishes.filter(dish => dish.name.toLowerCase().includes(query.trim().toLowerCase())) ?? [];
  return <section className="page group-page">
    <Link className="action-link" to="/groups">Your groups</Link>
    <div className="group-hero"><UsersRound size={34} aria-hidden="true" /><div>
      <h1>{cart ? cart.restaurant.name + " group order" : "Shared cart"}</h1>
      <p>Everyone can see the cart and edit their own selections.</p>
    </div>{cart && <StatusBadge status={cart.status} />}</div>
    {error && <CommerceNotice title="Shared cart unavailable" error><p>{error}</p></CommerceNotice>}
    {connection === "reconnecting" && <p role="status">Reconnecting to the shared cart…</p>}
    {!cart && !error && <CommerceLoading label="Loading shared cart" />}
    {link && <div className="group-share">
      <label>Share this group link<input readOnly value={link} onFocus={event => event.target.select()} /></label>
      <button type="button" onClick={() => void copy()}><Clipboard size={17} aria-hidden="true" /> Copy link</button>
    </div>}
    {feedback && <p role="status">{feedback}</p>}
    {actionError && <p role="alert">{actionError}</p>}
    {cart?.order_id && <Link className="primary action-link" to={"/orders/" + cart.order_id}>Track shared order</Link>}
    {cart && <div className="group-menu-layout">
      {canEdit && <section className="commerce-panel" aria-label="Shared restaurant menu">
        <h2>Shared menu</h2><p>One restaurant per group. Your saved preferences apply to your selections.</p>
        {menu && <RestaurantStatus availability={menu.restaurant} />}
        <label className="group-search"><Search size={17} aria-hidden="true" />
          <input aria-label="Search group menu" type="search" maxLength={60} value={query} onChange={event => setQuery(event.target.value)} />
        </label>
        {menuError ? <CommerceNotice title="Could not load the menu" error><p>{menuError}</p></CommerceNotice>
          : !menu ? <CommerceLoading label="Loading restaurant menu" />
          : !dishes.length ? <CommerceNotice title="No matching dishes" />
          : <div className="group-grid">{dishes.map(dish => <article className="group-menu-card" key={dish.id}>
            <h3>{dish.name}</h3><p>{money(dish.price)} · {dietNames[dish.veg_type] ?? dish.veg_type}</p>
            {dish.allergens.length > 0 && <small>Declared allergens {dish.allergens.join(", ")}</small>}
            <button type="button" disabled={!canMutate || !dish.eligible} aria-label={"Add " + dish.name + " to group cart"}
              onClick={() => void change(dish.id, 1, "add")}>
              <Plus size={16} aria-hidden="true" />{dish.eligible ? "Add to group" : "Unavailable for your selection"}
            </button>
          </article>)}</div>}
      </section>}
      <section className="group-session group-shared-cart" aria-label="Shared group cart" aria-busy={busy}>
        <h2>Shared cart</h2>
        <div className="group-total"><span>{cart.participants.length} members</span><strong>{money(cart.total)}</strong></div>
        <AnimatePresence initial={false}>
          {cart.participants.map(person => <motion.article className="group-person" key={person.participant_id}
            layout={reduce ? false : "position"} initial={reduce ? false : { opacity: 0 }} animate={{ opacity: 1 }}
            exit={reduce ? undefined : { opacity: 0 }} transition={{ duration: .18 }}>
            <div className="group-session-heading">
              <h3>{person.display_name}{person.participant_id === cart.viewer_participant_id ? " (you)" : ""}</h3>
              {person.is_host && <span className="group-tag">Leader</span>}
            </div>
            {!person.items.length && <p>No dishes selected yet.</p>}
            <ul className="group-lines">{person.items.map(item => <li key={item.dish_id}>
              <span>{item.quantity} × {item.name}</span><strong>{money(item.line_total)}</strong>
              {canEdit && person.participant_id === cart.viewer_participant_id && <QuantityButtons
                name={item.name} quantity={item.quantity} disabled={!canMutate}
                change={quantity => void change(item.dish_id, quantity, "set")} />}
            </li>)}</ul>
            <div className="group-total"><span>Subtotal</span><strong>{money(person.subtotal)}</strong></div>
          </motion.article>)}
        </AnimatePresence>
      </section>
    </div>}
    {leader && cart && canEdit && cart.total > 0 && <details className="commerce-panel group-leader-checkout">
      <summary>Review group checkout</summary>
      <Checkout token={token} group={id} restaurantId={restaurantId} />
    </details>}
  </section>;
}

export function GroupInvite() {
  const { invite = "" } = useParams();
  const navigate = useNavigate();
  const [token, setToken] = useState(() => sessionStorage.getItem("twiggy-token") ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    const signOut = () => setToken("");
    window.addEventListener("twiggy-signout", signOut);
    return () => window.removeEventListener("twiggy-signout", signOut);
  }, []);
  async function join() {
    setBusy(true);
    setError("");
    try {
      const result = await api<S["GroupAccountJoinView"]>(`/api/g/${encodeURIComponent(invite)}/join`, token, {
        method: "POST",
        // The join contract retains a guest name field. The server uses the verified account name.
        body: JSON.stringify({ display_name: "Member" }),
      });
      if (!result.group_id) throw new Error("Could not find your group membership.");
      navigate("/groups/" + result.group_id, { replace: true });
    } catch (cause) { setError(String(cause)); }
    finally { setBusy(false); }
  }
  if (!token) return <GuestGroup key={invite} />;
  return <main className="shell"><section className="page group-page">
    <Link className="brand group-guest-brand" to="/"><BrandMark /> Twiggy</Link>
    <div className="group-hero"><UsersRound size={34} aria-hidden="true" /><div>
      <h1>Join a group order</h1><p>Use your Twiggy account to edit your own items and follow the shared cart.</p>
    </div></div>
    <button type="button" className="primary" disabled={busy} onClick={() => void join()}>
      {busy ? "Joining…" : "Join with my account"}
    </button>
    {error && <p role="alert">{error}</p>}
  </section></main>;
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
    api<{ dishes: GuestDish[] }>("/api/g/" + invite + "/menu", "", {
      signal: controller.signal,
      headers: secret ? { "X-Participant-Secret": secret } : undefined,
    })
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
  }, [invite, retry, secret]);

  async function join() {
    setBusy(true);
    setError("");
    try {
      const joined = await api<components["schemas"]["GroupJoinView"]>("/api/g/" + invite + "/join", "", {
        method: "POST", body: JSON.stringify({ display_name: name, diet: diet || null, allergens: allergens.split(",").map(value => value.trim()).filter(Boolean) }),
      });
      if (!joined.participant_secret) throw new Error("No guest access was issued.");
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
          <button type="button" disabled={busy || status?.status !== "OPEN" || dish.eligible !== true}
            onClick={() => void change(dish, 1, "add")}><Plus size={16} aria-hidden="true" /> {dish.eligible === false ? "Unavailable for your selection" : "Add to group"}</button>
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
