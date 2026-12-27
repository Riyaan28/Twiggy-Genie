import { BrandMark } from "./BrandMark";
import { ArrowUpRight, Check, CircleAlert, Clock, Flame, Leaf, Plus, ReceiptText, ShoppingBag, Star } from "lucide-react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { memo, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../services/api";
import type { components } from "../types/types.gen";
import { pollWhileVisible, RestaurantStatus } from "./LiveTiming";
import { CommerceLoading, money } from "./CommerceUI";
import "../styles/genie.css";

export type DishCard = {
  dish_id?: string;
  item_number?: number;
  restaurant_id?: string;
  availability?: components["schemas"]["RestaurantAvailability"];
  name?: string;
  restaurant_name?: string;
  price?: number;
  eta_minutes?: number;
  veg_type?: string;
  allergens?: string[];
  spice_level?: number;
  rating?: number;
  prep_minutes?: number;
};

function photo(name = "", diet?: string) {
  if (/biryani/i.test(name) && diet === "nonveg") return "biryani";
  if (/dosa/i.test(name)) return "dosa";
  if (/noodle|chow mein/i.test(name)) return "noodles";
  return "thali";
}

const diets: Record<string, string> = {
  veg: "Vegetarian", nonveg: "Non-vegetarian", egg: "Eggetarian", eggetarian: "Eggetarian", jain: "Jain",
};

export const GenieReplyText = memo(function GenieReplyText({ text }: { text: string }) {
  return text.split(/(\*\*[^*\n]+\*\*)/).map((part, index) =>
    index % 2 === 1 ? <strong key={index}>{part.slice(2, -2)}</strong> : part,
  );
});

export function GenieRecommendations({ cards, onAdd, token }: {
  cards: DishCard[];
  onAdd: (id: string) => Promise<void>;
  token: string;
}) {
  const [adding, setAdding] = useState<string[]>([]);
  const [added, setAdded] = useState<string[]>([]);
  const reduce = useReducedMotion();
  const [availability, setAvailability] = useState<Record<string, components["schemas"]["RestaurantAvailability"]>>({});
  const ids = [...new Set(cards.map(card => card.restaurant_id).filter(Boolean))].sort().join(",");
  useEffect(() => {
    if (!ids) return;
    const controller = new AbortController();
    const stop = pollWhileVisible(async () => {
      const updates = await Promise.allSettled(ids.split(",").map(id => api<components["schemas"]["RestaurantView"]>(
        "/api/restaurants/" + encodeURIComponent(id), token, { signal: controller.signal },
      )));
      if (!controller.signal.aborted) {
        setAvailability(current => ({
          ...current, ...Object.fromEntries(updates.flatMap(result =>
            result.status === "fulfilled" ? [[result.value.id, result.value]] : [],
          )),
        }));
      }
    }, 15000);
    return () => { stop(); controller.abort(); };
  }, [ids, token]);
  async function add(id: string) {
    setAdding(current => [...current, id]);
    try {
      await onAdd(id);
      setAdded(current => [...current, id]);
    } catch {
      // The conversation owns cart error feedback.
    } finally {
      setAdding(current => current.filter(item => item !== id));
    }
  }
  return <section className="genie-recommendations" aria-label="Recommendations">
    <div className="genie-recommendation-heading"><h3>Recommended dishes</h3><small>Illustrative food photos</small></div>
    <div className="genie-card-grid">{cards.map(card => {
      const live = (card.restaurant_id && availability[card.restaurant_id]) || card.availability;
      return (
      <motion.article key={card.dish_id}
        initial={reduce ? false : { opacity: 0, y: 6 }}
        animate={{ opacity: 1, y: 0 }} transition={{ duration: .18 }} className="genie-recommendation">
        <div className="genie-food-photo" data-food={photo(card.name, card.veg_type)} aria-hidden="true" />
        <div className="genie-card-content">
          <div className="genie-card-badges">
            {card.veg_type && <span className="genie-diet" data-diet={card.veg_type}><Leaf size={13} aria-hidden="true" />{diets[card.veg_type] ?? card.veg_type}</span>}
            {card.rating != null && <span className="rating"><Star size={13} aria-hidden="true" />{card.rating}</span>}
          </div>
          <h4>{card.name}</h4>
          {card.restaurant_name && <p className="genie-subtle">{card.restaurant_name}</p>}
          {live && <RestaurantStatus availability={live} />}
          <div className="genie-card-price">
            {card.price != null && <strong>{money(card.price)}</strong>}
            {card.eta_minutes != null && <span><Clock size={14} aria-hidden="true" />{card.eta_minutes} min</span>}
          </div>
          <div className="genie-card-details">
            {card.spice_level != null && <span><Flame size={14} aria-hidden="true" />Spice {card.spice_level}/5</span>}
            {card.prep_minutes != null && <span>Prep {card.prep_minutes} min</span>}
            {card.allergens && <span>Allergens: {card.allergens.join(", ") || "None declared"}</span>}
          </div>
          {card.item_number != null
            ? <small className="genie-item-number">Item #{card.item_number}</small>
            : card.dish_id && <small>Item {card.dish_id}</small>}
          {card.dish_id && <motion.button type="button" className="primary genie-add"
            whileTap={{ opacity: .78 }} onClick={() => void add(card.dish_id!)}
            disabled={adding.includes(card.dish_id) || live?.is_open === false}>
            {added.includes(card.dish_id) ? <Check size={16} aria-hidden="true" /> : <Plus size={16} aria-hidden="true" />}
            {live?.is_open === false ? "Restaurant closed" : adding.includes(card.dish_id) ? "Adding…" : "Add to cart"}
          </motion.button>}
        </div>
      </motion.article>
    ); })}</div>
  </section>;
}

export function GenieCart({ token, revision, pendingApproval }: {
  token: string;
  revision: number;
  pendingApproval: boolean;
}) {
  const reduce = useReducedMotion();
  const [cart, setCart] = useState<components["schemas"]["CartView"] | null>(null);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    api<components["schemas"]["CartView"]>("/api/cart", token, { signal: controller.signal })
      .then(result => {
        if (!controller.signal.aborted) { setCart(result); setError(""); }
      })
      .catch(() => {
        if (!controller.signal.aborted) setError("The cart couldn’t be refreshed.");
      });
    return () => controller.abort();
  }, [token, revision, retry]);
  const items = cart?.items ?? [];
  const count = items.reduce((sum, item) => sum + item.quantity, 0);
  return <aside className="genie-cart" aria-labelledby="genie-cart-heading">
    <div className="genie-cart-heading">
      <span className="genie-icon-tile"><ShoppingBag size={19} aria-hidden="true" /></span>
      <div><h2 id="genie-cart-heading">Your cart</h2>{cart && !error && <p>{count} {count === 1 ? "item" : "items"}</p>}</div>
    </div>
    {pendingApproval && <p className="genie-cart-progress"><ReceiptText size={17} aria-hidden="true" /> Order awaiting approval in chat</p>}
    {error ? <div className="genie-cart-empty"><p role="status">{error}</p><button type="button" onClick={() => { setError(""); setRetry(value => value + 1); }}>Retry</button></div>
      : !cart ? <CommerceLoading label="Loading cart" />
      : !count ? <div className="genie-cart-empty"><p>Your cart is empty.</p><span>Dishes you add will appear here.</span></div>
      : <>
          {cart.restaurant_name && <p className="genie-cart-restaurant">{cart.restaurant_name}</p>}
          <ul className="genie-cart-items"><AnimatePresence initial={false}>
            {items.map(item => <motion.li key={item.dish_id} layout={reduce ? false : "position"}
              initial={reduce ? false : { opacity: 0 }} animate={{ opacity: 1 }}
              exit={reduce ? undefined : { opacity: 0 }} transition={{ duration: .16 }}>
              <span className="genie-food-photo" data-food={photo(item.name, item.veg_type)} aria-hidden="true" />
              <div><strong>{item.name}</strong><small>{item.quantity} × {money(item.unit_price)}</small></div>
              <strong>{money(item.line_total)}</strong>
            </motion.li>)}
          </AnimatePresence></ul>
          <dl className="genie-cart-total"><dt>Cart total</dt><dd>{money(cart.total)}</dd></dl>
          {cart.eta_minutes != null && <p className="genie-cart-eta"><Clock size={15} aria-hidden="true" /> Estimated delivery: {cart.eta_minutes} min</p>}
          <small>Illustrative thumbnails</small>
        </>}
    <div className="genie-cart-links">
      <Link to="/cart">View cart <ArrowUpRight size={14} aria-hidden="true" /></Link>
      <Link to="/orders">Track orders <ArrowUpRight size={14} aria-hidden="true" /></Link>
    </div>
  </aside>;
}

export function GenieMessageIcon({ role }: { role: string }) {
  if (role === "Genie") return <BrandMark brand="genie" />;
  const Icon = role === "Error" ? CircleAlert : role === "Preview" ? ReceiptText : Clock;
  return <span className="genie-message-icon" aria-hidden="true"><Icon size={16} /></span>;
}
