import { pollWhileVisible, RestaurantStatus } from "./LiveTiming";
import { ArrowRight, Clock, MapPin, Search, Star, UsersRound } from "lucide-react";
import { motion, useReducedMotion } from "motion/react";
import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../services/api";
import type { components } from "../types/types.gen";
import { BrandMark } from "./BrandMark";
import { CommerceLoading, money } from "./CommerceUI";
import "../styles/home-group.css";

type Restaurant = components["schemas"]["RestaurantView"];
const cities = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"];
const categories = [
  { name: "South Indian", food: "dosa" }, { name: "Biryani", food: "biryani" },
  { name: "Chinese", food: "noodles" }, { name: "North Indian", food: "thali" },
];

function browseUrl(city: string, filter?: { cuisine: string } | { q: string }) {
  return "/restaurants?" + new URLSearchParams({ city, ...filter });
}

export function HomePage({ token }: { token: string }) {
  const reduce = useReducedMotion();
  const navigate = useNavigate();
  const [city, setCity] = useState("");
  const [query, setQuery] = useState("");
  const [restaurants, setRestaurants] = useState<Restaurant[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    api<components["schemas"]["MeResponse"]>("/api/me", token, { signal: controller.signal })
      .then(result => { if (!controller.signal.aborted) setCity(current => current || result.profile?.city || "Pune"); })
      .catch(() => { if (!controller.signal.aborted) setCity(current => current || "Pune"); });
    return () => controller.abort();
  }, [token]);
  useEffect(() => {
    if (!city) return;
    const controller = new AbortController();
    setLoading(true);
    setError("");
    const stop = pollWhileVisible(() => api<{ restaurants: Restaurant[] }>("/api/restaurants?" + new URLSearchParams({ city, limit: "3", open_only: "false" }), token, { signal: controller.signal })
      .then(result => { if (!controller.signal.aborted) setRestaurants(result.restaurants ?? []); })
      .catch(() => { if (!controller.signal.aborted) setError("Restaurants couldn’t be loaded."); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); }), 15000);
    return () => { stop(); controller.abort(); };
  }, [city, token]);

  const dishes = restaurants.flatMap(restaurant => (restaurant.matching_dishes ?? [])
    .filter(dish => restaurant.is_open && dish.eligible)
    .map(dish => ({ restaurant, dish }))).slice(0, 3);

  return <section className="page twiggy-home">
    <div className="home-hero">
      <div className="home-hero-copy">
        <h1>What sounds good today?</h1>
        <p>Find your favourite dish, get a recommendation from Genie, or bring everyone to the table.</p>
        <form className="home-search" onSubmit={event => { event.preventDefault(); navigate(browseUrl(city, { q: query.trim() })); }}>
          <label><MapPin size={17} aria-hidden="true" /><select value={city} aria-label="Location" onChange={event => setCity(event.target.value)}>
            {!city && <option value="" disabled>Choose city</option>}
            {cities.map(name => <option key={name}>{name}</option>)}
          </select></label>
          <input type="search" aria-label="Search dishes" placeholder="Search for dosa, biryani…" maxLength={60} value={query} onChange={event => setQuery(event.target.value)} />
          <button type="submit" className="primary"><Search size={18} aria-hidden="true" /> Search</button>
        </form>
        <Link className="home-hero-genie" to="/genie"><BrandMark brand="genie" /> Ask Genie <ArrowRight size={16} aria-hidden="true" /></Link>
      </div>
      <div className="home-hero-image" aria-hidden="true" />
    </div>
    <motion.section className="home-section" initial={reduce ? false : { opacity: 0, y: 12 }}
      whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true, amount: .15 }} transition={{ duration: .22 }}>
      <div className="home-section-head"><h2>Explore by cuisine</h2><Link to={browseUrl(city)}>Browse all <ArrowRight size={16} aria-hidden="true" /></Link></div>
      <div className="home-categories">{categories.map(category =>
        <Link key={category.name} to={browseUrl(city, { cuisine: category.name })}>
          <span className="home-food" data-food={category.food} aria-hidden="true" /><span>{category.name}</span>
        </Link>)}</div>
    </motion.section>
    <section className="home-section" aria-label="Featured restaurants">
      <div className="home-section-head"><h2>{city ? "Restaurants in " + city : "Restaurants near you"}</h2><small>Illustrative food photos</small></div>
      {loading ? <CommerceLoading label="Loading restaurants" /> : error ? <p role="alert">{error}</p> : !restaurants.length ? <p>No restaurants are available for this search.</p>
        : <div className="home-list">{restaurants.map(restaurant =>
          <article className="home-restaurant" key={restaurant.id}>
            <span className="home-food" data-food={categories.find(category => category.name === restaurant.cuisine)?.food ?? "thali"} aria-hidden="true" />
            <div><h3><Link to={"/restaurants/" + restaurant.id}>{restaurant.name}</Link></h3>
              <p>{restaurant.cuisine}</p>
              <RestaurantStatus availability={restaurant} />
              <div className="home-meta"><span className="rating"><Star size={13} aria-hidden="true" /> {restaurant.rating}</span>
                <span><Clock size={15} aria-hidden="true" /> {restaurant.travel_minutes} min travel</span></div>
            </div>
          </article>)}</div>}
    </section>
    {dishes.length > 0 && !loading && !error && <section className="home-section"><h2>Dishes to discover</h2>
      <div className="home-list">{dishes.map(({ restaurant, dish }) => <article key={dish.id}>
        <h3><Link to={"/restaurants/" + restaurant.id}>{dish.name}</Link></h3>
        <p>{restaurant.name}</p><strong>{money(dish.price)}</strong>
      </article>)}</div>
    </section>}
    <section className="home-group-banner"><UsersRound size={30} aria-hidden="true" />
      <div><h2>Good food for the whole group</h2><p>Pick one restaurant, share an invite, and let everyone add their own dishes.</p></div>
      <Link className="primary action-link" to="/groups">Order with friends <ArrowRight size={16} aria-hidden="true" /></Link>
    </section>
    <footer className="home-footer"><Link className="brand" to="/"><BrandMark /> Twiggy</Link><Link to="/genie">Genie AI</Link><Link to="/orders">Your orders</Link></footer>
  </section>;
}
