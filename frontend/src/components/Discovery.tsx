import { GroupHost } from "./GroupOrdering";
import {
  ArrowLeft, ArrowRight, ArrowUpRight, Bean, Beef, Check, Clock, Egg, Fish, Flame, IceCreamBowl,
  Leaf, MapPin, Plus, Salad, Search, SlidersHorizontal, Soup, Star, UsersRound, Utensils,
} from "lucide-react";
import { motion } from "motion/react";
import { useEffect, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { Checkout } from "../Shopping";
import { api } from "../services/api";
import type { components } from "../types/types.gen";
import "../styles/discovery.css";

type Restaurant = components["schemas"]["RestaurantView"];
type Menu = components["schemas"]["MenuView"];
const cuisines = [
  { name: "South Indian", Icon: Leaf }, { name: "Chinese", Icon: Soup },
  { name: "Street Food", Icon: Utensils }, { name: "Healthy", Icon: Salad },
  { name: "North Indian", Icon: Bean }, { name: "Seafood", Icon: Fish },
  { name: "Biryani", Icon: Flame }, { name: "Desserts", Icon: IceCreamBowl },
];
const currency = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", minimumFractionDigits: 0, maximumFractionDigits: 2 });
const formatPrice = (price: number) => currency.format(price);

function foodArt(cuisine: string) {
  if (cuisine === "Biryani") return "biryani";
  if (cuisine === "South Indian") return "dosa";
  if (cuisine === "Chinese") return "noodles";
  return "thali";
}

function DiscoverySkeleton({ label }: { label: string }) {
  return <div className="discovery-skeleton" role="status">
    <span className="sr-only">{label}</span>
    <div className="discovery-grid" aria-hidden="true">
      {[1, 2, 3].map(key => <div className="discovery-placeholder" key={key}><i /><span /><span /></div>)}
    </div>
  </div>;
}

function DiscoveryNotice({ title, message, retry }: { title: string; message: string; retry?: () => void }) {
  return <div className="discovery-notice" role={retry ? "alert" : "status"}>
    <strong>{title}</strong><p>{message}</p>
    {retry && <button type="button" onClick={retry}>Try again</button>}
  </div>;
}

const cities = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"];

function Suggestions({ token }: { token: string }) {
  type SuggestionsData = {
    items: {dish: {id: string; name: string; price: number}; restaurant: {id: string; name: string}}[];
    context: {time_bucket?: string; weather_class?: string | null; temperature_c?: number | null};
  };
  const [data, setData] = useState<SuggestionsData | null>(null);
  const [error, setError] = useState("");
  const [feedback, msg] = useState("");
  const [adding, setAdding] = useState("");
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    api<SuggestionsData>("/api/suggestions?limit=3", token, { signal: controller.signal })
      .then(result => { if (!controller.signal.aborted) { setData(result); setError(""); } })
      .catch(cause => { if (!controller.signal.aborted) setError(String(cause)); });
    return () => controller.abort();
  }, [token, retry]);
  async function add(id: string, name: string) {
    setAdding(id);
    msg("");
    try {
      await api("/api/cart/items", token, {method: "POST", body: JSON.stringify({dish_id: id, quantity: 1})});
      msg(name + " added to cart.");
    } catch (cause) { msg(String(cause)); }
    finally { setAdding(""); }
  }
  return <section className="discovery-section" aria-label="Suggestions">
    <h2>Suggestions for you</h2>
    {error ? <DiscoveryNotice title="Suggestions unavailable" message={error} retry={() => { setError(""); setRetry(value => value + 1); }} />
      : !data ? <DiscoverySkeleton label="Loading suggestions" />
      : <>
          <p className="discovery-muted">
            {[
              data.context.time_bucket?.replaceAll("_", " "),
              data.context.weather_class?.replaceAll("_", " ") ?? "Weather unavailable",
              data.context.temperature_c == null ? null : data.context.temperature_c + "°C",
            ].filter(Boolean).join(" · ")}
          </p>
          {!data.items.length && <p className="discovery-muted">Nothing open matches your dietary profile right now.</p>}
          <div className="discovery-grid">{data.items.map(item =>
            <article className="discovery-dish" key={item.dish.id}>
              <h3><Link to={"/restaurants/" + item.restaurant.id}>{item.dish.name}</Link></h3>
              <p className="discovery-muted">{item.restaurant.name}</p>
              <strong>{formatPrice(item.dish.price)}</strong>
              <motion.button className="primary discovery-add" whileTap={{ opacity: 0.75 }}
                disabled={!!adding} onClick={() => void add(item.dish.id, item.dish.name)}>
                <Plus size={17} aria-hidden="true" />{adding === item.dish.id ? "Adding…" : "Add to cart"}
              </motion.button>
            </article>
          )}</div>
          {feedback && <p className="discovery-feedback" role="status">{feedback}</p>}
        </>}
  </section>;
}

export function Browse({ token }: { token: string }) {
  const [params] = useSearchParams();
  const [configured,ready]=useState(false);
  const [city, setCity] = useState(() => cities.find(value => value === params.get("city")) ?? "");
  const [cuisine, setCuisine] = useState(() => cuisines.find(value => value.name === params.get("cuisine"))?.name ?? "");
  const [query, setQuery] = useState(() => (params.get("q") ?? "").slice(0, 60));
  const [vegOnly, setVegOnly] = useState(false);
  const [price, setPrice] = useState("");
  const [spice, setSpice] = useState("");
  const [results, setResults] = useState<Restaurant[]>([]);
  const [warning, setWarning] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    api<{ profile: { city: string | null; diet?:string } }>("/api/me", token, { signal: controller.signal })
      .then(data => {ready(!!data.profile?.city && !!data.profile?.diet);setCity(current => current || data.profile?.city || "Pune");})
      .catch(() => { if (!controller.signal.aborted) setCity("Pune"); });
    return () => controller.abort();
  }, [token]);
  useEffect(() => {
    if (!city) return;
    const controller = new AbortController();
    setLoading(true);
    setWarning("");
    setError("");
    const params = new URLSearchParams({ city, limit: "25" });
    if (cuisine) params.set("cuisine", cuisine);
    if (query) params.set("dish_query", query);
    if (vegOnly) params.set("veg_only", "true");
    if (price) params.set("max_price", price);
    if (spice) params.set("spice_min", spice);
    api<{ restaurants: Restaurant[]; warnings: string[] }>("/api/restaurants?" + params, token, { signal: controller.signal })
      .then(data => { if (!controller.signal.aborted) { setResults(data.restaurants); setWarning(data.warnings.join(", ")); } })
      .catch(cause => { if (!controller.signal.aborted) setError(String(cause)); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [city, cuisine, query, vegOnly, price, spice, token, retry]);
  return <section className="page discovery">
    <div className="discovery-hero">
      <div>
        <h1>Find something delicious</h1>
        <p>Explore restaurants and find dishes that fit your cravings.</p>
        <Link className="primary action-link" to="/genie">Ask Genie <ArrowUpRight size={16} aria-hidden="true" /></Link>
      </div>
    </div>
    <div className="discovery-filters">
      <label className="discovery-search">Search dishes
        <span><Search size={19} aria-hidden="true" /><input type="search" placeholder="Try biryani, dosa…" value={query} onChange={event => setQuery(event.target.value)} maxLength={60} /></span>
      </label>
      <div className="discovery-filter-row">
        <label><span id="discovery-location-label">Location</span><select aria-labelledby="discovery-location-label" value={city} onChange={event => setCity(event.target.value)}>
          {!city && <option value="" disabled>Loading…</option>}
          {cities.map(cityName => <option key={cityName}>{cityName}</option>)}
        </select></label>
        <label><span id="discovery-cuisine-label">Cuisine</span><select aria-labelledby="discovery-cuisine-label" value={cuisine} onChange={event => setCuisine(event.target.value)}>
          <option value="">All cuisines</option>{cuisines.map(({name}) => <option key={name}>{name}</option>)}
        </select></label>
        <label>Budget up to ₹ <input type="number" min="1" placeholder="Any" value={price} onChange={event => setPrice(event.target.value)} /></label>
        <label><span id="discovery-spice-label">Spice</span><select aria-labelledby="discovery-spice-label" value={spice} onChange={event => setSpice(event.target.value)}>
          <option value="">Any level</option>{[0, 1, 2, 3, 4, 5].map(level => <option key={level} value={level}>{level} / 5</option>)}
        </select></label>
        <label className="discovery-checkbox"><input type="checkbox" checked={vegOnly} onChange={event => setVegOnly(event.target.checked)} /> Vegetarian only</label>
      </div>
    </div>
    <fieldset className="discovery-categories">
      <legend>Explore by cuisine</legend>
      <div>
        <button type="button" aria-pressed={!cuisine} onClick={() => setCuisine("")}><SlidersHorizontal size={18} aria-hidden="true" /> All cuisines</button>
        {cuisines.map(({name, Icon}) => <button type="button" key={name} aria-pressed={cuisine === name} onClick={() => setCuisine(cuisine === name ? "" : name)}>
          <Icon size={18} aria-hidden="true" /> {name}
        </button>)}
      </div>
    </fieldset>
    {configured && <Suggestions token={token} />}
    <section className="discovery-section" aria-label="Restaurant results">
      <div className="discovery-heading">
        <h2>{loading || error ? "Restaurants" : results.length + (results.length === 1 ? " restaurant" : " restaurants") + (city ? " in " + city : "")}</h2>
        {results.length > 0 && !loading && !error && <small>Illustrative food photography</small>}
      </div>
      {warning && <p role="status" className="discovery-muted">{warning}</p>}
      {loading ? <DiscoverySkeleton label="Loading restaurants" />
        : error ? <DiscoveryNotice title="Restaurants could not be loaded" message={error} retry={() => setRetry(value => value + 1)} />
        : !results.length ? <DiscoveryNotice title="No matching restaurants" message="Try another dish, cuisine, or budget." />
        : <div className="discovery-grid">{results.map(restaurant => (
          <article className="discovery-restaurant" key={restaurant.id}>
            <div className="discovery-photo" data-food={foodArt(restaurant.cuisine)} aria-hidden="true" />
            <div className="discovery-restaurant-body">
              <div className="discovery-meta">
                <span>{restaurant.cuisine}</span>
                <span className="rating"><Star size={13} aria-hidden="true" /> {restaurant.rating}</span>
              </div>
              <h3><Link to={"/restaurants/" + restaurant.id}>{restaurant.name}</Link></h3>
              <p className="discovery-muted">{restaurant.description}</p>
              <div className="discovery-meta">
                <span><Clock size={15} aria-hidden="true" /> {restaurant.travel_minutes} min travel</span>
                {restaurant.price_band != null && <span>Price tier {restaurant.price_band}/4</span>}
              </div>
              <div className="discovery-card-footer">
                {typeof restaurant.is_open === "boolean" && <span>{restaurant.outside_listed_hours ? "Outside listed hours" : restaurant.is_open ? "Open" : "Closed"}</span>}
                <Link to={"/restaurants/" + restaurant.id}>View menu <ArrowRight size={15} aria-hidden="true" /></Link>
              </div>
            </div>
          </article>
        ))}</div>}
    </section>
  </section>;
}

export function MenuPage({ token }: { token: string }) {
  const { id } = useParams();
  const [menu, setMenu] = useState<Menu | null>(null);
  const [error, setError] = useState("");
  const [loadError, setLoadError] = useState("");
  const [loading, setLoading] = useState(true);
  const [retry, setRetry] = useState(0);
  const [query, setQuery] = useState("");
  const [eligibleOnly, setEligibleOnly] = useState(false);
  const [cartMessage, setCartMessage] = useState("");
  const [addingDish, setAddingDish] = useState("");
  const [addedDish, setAddedDish] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setLoadError("");
    const params = new URLSearchParams();
    if (query) params.set("q", query);
    if (eligibleOnly) params.set("eligible_only", "true");
    api<Menu>("/api/restaurants/" + encodeURIComponent(id ?? "") + "/menu?" + params, token, { signal: controller.signal })
      .then(result => { if (!controller.signal.aborted) setMenu(result); })
      .catch(cause => { if (!controller.signal.aborted) setLoadError(String(cause)); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [id, token, query, eligibleOnly, retry]);
  const [invite,setInvite] = useState(() => location.hash.slice(1));
  const [host,setHost] = useState("");
  const [participant,setParticipant] = useState("");
  async function groupAction() {
    try {
      if (!invite) {
        const group = await api<components["schemas"]["GroupCreateView"]>("/api/groups",token,{method:"POST",body:JSON.stringify({restaurant_id:id})});
        setInvite(group.join_url.split("/").pop()!);
        setHost(group.group_id);
        setParticipant(group.participant_secret);
      } else {
        const me = await api<components["schemas"]["MeResponse"]>("/api/me",token);
        const joined = await api<components["schemas"]["GroupJoinView"]>("/api/g/"+invite+"/join","",{method:"POST",body:JSON.stringify({display_name:me.user.name,diet:me.profile.diet,allergens:me.profile.allergens})});
        setParticipant(joined.participant_secret);
      }
    } catch(e){setError(String(e));}
  }
  async function addToCart(dishId: string) {
    setAddingDish(dishId);
    setAddedDish("");
    setCartMessage("");
    try {
      if (participant) await api("/api/g/"+invite+"/items","",{method:"POST",headers:{"X-Participant-Secret":participant},body:JSON.stringify({dish_id:dishId,quantity:1})});
      else await api("/api/cart/items", token, { method: "POST", body: JSON.stringify({ dish_id: dishId, quantity: 1, mode: "add" }) });
      setAddedDish(dishId);
      setCartMessage(participant ? "Added to the group order." : "Added to your cart.");
    } catch (cause) {
      setCartMessage(String(cause));
    } finally {
      setAddingDish("");
    }
  }
  const groupedDishes = menu ? Array.from(menu.dishes.reduce((groups, dish) => {
    const key = dish.name.trim().toLowerCase();
    const current = groups.get(key) ?? [];
    current.push(dish);
    groups.set(key, current);
    return groups;
  }, new Map<string, typeof menu.dishes>()).values()) : [];
  const restaurant = menu?.restaurant;
  return <section className="page discovery">
    <Link className="discovery-back" to="/restaurants"><ArrowLeft size={17} aria-hidden="true" /> Back to restaurants</Link>
    <div className="discovery-menu-header">
      <div>
        <h1>{restaurant?.name ?? "Restaurant menu"}</h1>
        {restaurant && <div className="discovery-meta">
          <span><MapPin size={15} aria-hidden="true" /> {[restaurant.cuisine, restaurant.city].filter(Boolean).join(" · ")}</span>
          <span className="rating"><Star size={13} aria-hidden="true" /> {restaurant.rating}</span>
          <span><Clock size={15} aria-hidden="true" /> {restaurant.travel_minutes} min travel</span>
        </div>}
      </div>
      <div className="discovery-menu-actions">
        {restaurant && <div className="discovery-photo discovery-menu-photo" data-food={foodArt(restaurant.cuisine)} aria-hidden="true" />}
        {!participant && <button type="button" onClick={() => void groupAction()}><UsersRound size={17} aria-hidden="true" /> {invite ? "Join group order" : "Order with friends"}</button>}
      </div>
    </div>
    {error && <p role="alert">{error}</p>}
    {host && <>
      <GroupHost token={token} id={host} invite={invite} secret={participant} />
      <Checkout token={token} group={host} />
    </>}
    <div className="discovery-filters discovery-menu-filters">
      <label className="discovery-search">Find dish
        <span><Search size={19} aria-hidden="true" /><input type="search" value={query} maxLength={60} onChange={event => setQuery(event.target.value)} /></span>
      </label>
      <label className="discovery-checkbox"><input type="checkbox" checked={eligibleOnly} onChange={event => setEligibleOnly(event.target.checked)} /> Show only dishes that match my dietary preferences</label>
    </div>
    <section className="discovery-section" aria-label="Menu items">
      <h2>On the menu</h2>
      {cartMessage && <p className="discovery-feedback" role="status">{cartMessage}</p>}
      {loading ? <DiscoverySkeleton label="Loading menu" />
        : loadError ? <DiscoveryNotice title="The menu could not be loaded" message={loadError} retry={() => setRetry(value => value + 1)} />
        : !groupedDishes.length ? <DiscoveryNotice title="No matching dishes" message="Try a different dish name or update the dietary filter." />
        : <div className="discovery-grid">{groupedDishes.map(group => {
          const dish = group[0];
          const diet = dish.veg_type === "veg" ? {label: "Vegetarian", Icon: Leaf}
            : dish.veg_type === "nonveg" ? {label: "Non-vegetarian", Icon: Beef}
            : ["egg", "eggetarian"].includes(dish.veg_type) ? {label: "Eggetarian", Icon: Egg}
            : null;
          const blockReason = dish.blocked_by.map(block => block.allergen ? "Contains " + block.allergen
            : block.code === "DIET_BLOCKED" ? "Outside your selected diet"
            : block.code.toLowerCase().replaceAll("_", " ")).join(", ");
          return <article className="discovery-dish" key={dish.id}>
            <div className="discovery-badges">
              {diet && <span className="discovery-badge" data-diet={dish.veg_type}><diet.Icon size={15} aria-hidden="true" /> {diet.label}</span>}
              {dish.jain_friendly && <span className="discovery-badge">Jain-friendly</span>}
            </div>
            <h3>{dish.name}</h3>
            <div className="discovery-meta">
              <strong>{formatPrice(dish.price)}</strong>
              {dish.rating != null && <span className="rating"><Star size={13} aria-hidden="true" /> {dish.rating}</span>}
            </div>
            <div className="discovery-meta">
              <span><Clock size={15} aria-hidden="true" /> {dish.eta_minutes} min ETA</span>
              <span><Flame size={15} aria-hidden="true" /> Spice {dish.spice_level}/5</span>
            </div>
            <p className={dish.eligible ? "discovery-eligible" : "discovery-blocked"}>{dish.eligible ? "Suits your profile" : blockReason || "Outside your preferences"}</p>
            <p className="discovery-muted">{dish.allergens.length ? "Allergens: " + dish.allergens.join(", ") : "No declared allergens"}</p>
            {group.length > 1 && <small>{group.length} menu variants grouped</small>}
            <motion.button className="primary discovery-add" whileTap={{ opacity: 0.75 }}
              disabled={!dish.eligible || !!addingDish || (!!invite && !participant)} onClick={() => void addToCart(dish.id)}>
              {addedDish === dish.id ? <Check size={17} aria-hidden="true" /> : <Plus size={17} aria-hidden="true" />}
              {addingDish === dish.id ? "Adding…" : dish.eligible ? (participant ? "Add to group order" : "Add to cart") : "Not eligible"}
            </motion.button>
          </article>;
        })}</div>}
    </section>
  </section>;
}
