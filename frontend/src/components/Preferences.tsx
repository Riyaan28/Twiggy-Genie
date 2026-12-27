import { useEffect, useState, type FormEvent } from "react";
import {
  ArrowRight, Bean, Check, Drumstick, Egg, IndianRupee, Leaf, MapPin,
  Milk, Nut, Salad, Shell, Shield, SlidersHorizontal, Wheat,
} from "lucide-react";
import { motion } from "motion/react";
import { Link } from "react-router-dom";
import { api } from "../services/api";
import type { components } from "../types/types.gen";
import "../styles/preferences.css";

type Profile = components["schemas"]["ProfileView"];

const cities = ["Pune", "Mumbai", "Delhi", "Bengaluru", "Chennai", "Hyderabad"];
const diets = [
  { value: "veg", label: "Vegetarian", Icon: Leaf },
  { value: "nonveg", label: "Non-vegetarian", Icon: Drumstick },
  { value: "eggetarian", label: "Eggetarian", Icon: Egg },
  { value: "jain", label: "Jain", Icon: Salad },
] as const;
const allergens = [
  { value: "dairy", Icon: Milk },
  { value: "gluten", Icon: Wheat },
  { value: "soy", Icon: Bean },
  { value: "peanut", Icon: Nut },
  { value: "tree_nut", Icon: Nut },
  { value: "egg", Icon: Egg },
  { value: "shellfish", Icon: Shell },
] as const;

export function Preferences({ token, onSaved }: { token: string; onSaved?: () => void }) {
  const [profile, set] = useState<Profile | null>(null);
  const [feedback, msg] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    api<{ profile: Profile }>("/api/me/profile", token, { signal: controller.signal })
      .then(result => { if (!controller.signal.aborted) set(result.profile); })
      .catch(error => { if (!controller.signal.aborted) msg(String(error)); });
    return () => controller.abort();
  }, [token]);

  function update(patch: Partial<Profile> | ((current: Profile) => Partial<Profile>)) {
    set(current => current ? { ...current, ...(typeof patch === "function" ? patch(current) : patch) } : current);
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!profile || saving) return;
    setSaving(true);
    msg("");
    try {
      await api("/api/me/profile", token, {
        method: "PATCH",
        body: JSON.stringify({
          diet: profile.diet,
          city: profile.city,
          allergens: profile.allergens,
          address_text: profile.address?.line1 || null,
          default_budget: profile.default_budget,
        }),
      });
      msg("Preferences saved.");
      onSaved?.();
    } catch (error) {
      msg(String(error));
    } finally { setSaving(false); }
  }

  return (
    <section className="preferences page">
      <div className="preferences-heading">
        <div>
          <h1>Food preferences</h1>
          <p>Tell Genie what fits your diet and budget, and what to leave out.</p>
        </div>
        <div className="preferences-illustration" aria-hidden="true" />
      </div>
      {profile && (
        <form onSubmit={save} aria-busy={saving}>
          <fieldset className="preferences-panel">
            <legend>Diet</legend>
            <div className="diet-options">
              {diets.map(({ value, label, Icon }) => (
                <label className="preference-option diet-option" key={value}>
                  <input type="radio" name="diet" required checked={profile.diet === value}
                    onChange={() => update({ diet: value })} />
                  <span className="preference-icon"><Icon size={21} aria-hidden="true" /></span>
                  <span>{label}</span>
                  <Check className="preference-indicator" size={17} aria-hidden="true" />
                </label>
              ))}
            </div>
          </fieldset>

          <fieldset className="preferences-panel">
            <legend>Allergens to avoid</legend>
            <p className="preferences-description"><Shield size={16} aria-hidden="true" /> Select all ingredients you need to avoid.</p>
            <div className="allergen-options">
              {allergens.map(({ value, Icon }) => (
                <label className="preference-option allergen-option" key={value}>
                  <input type="checkbox" checked={profile.allergens.includes(value)}
                    onChange={event => {
                      const checked = event.target.checked;
                      update(current => ({ allergens: checked
                        ? [...current.allergens, value]
                        : current.allergens.filter(allergen => allergen !== value) }));
                    }} />
                  <Icon size={17} aria-hidden="true" />
                  <span>{value.replace("_", " ")}</span>
                  <Check className="preference-indicator" size={15} aria-hidden="true" />
                </label>
              ))}
            </div>
          </fieldset>

          <fieldset className="preferences-panel">
            <legend>Delivery and budget</legend>
            <div className="preference-fields">
              <label>City
                <span className="preference-field">
                  <MapPin size={17} aria-hidden="true" />
                  <select required value={profile.city || ""} onChange={event => update({ city: event.target.value as Profile["city"] })}>
                    <option disabled value="">Choose city</option>
                    {cities.map(city => <option key={city}>{city}</option>)}
                  </select>
                </span>
              </label>
              <label>Default budget
                <span className="preference-field">
                  <IndianRupee size={17} aria-hidden="true" />
                  <input type="number" min="50" max="20000" value={profile.default_budget ?? 500}
                    onChange={event => update({ default_budget: Number(event.target.value) })} />
                </span>
              </label>
              <label className="preference-address">Delivery address
                <input maxLength={300} value={profile.address?.line1 || ""} onChange={event => {
                  const line1 = event.target.value;
                  update(current => ({ address: {
                    line1,
                    city: current.city,
                    lat: current.address?.lat ?? null,
                    lng: current.address?.lng ?? null,
                  } }));
                }} />
              </label>
            </div>
          </fieldset>
          {!onSaved && (
            <p className="preferences-spice">
              <SlidersHorizontal size={17} aria-hidden="true" />
              Adjust spice level for individual searches in <Link to="/restaurants">Browse</Link>.
            </p>
          )}
          <div className="preferences-actions">
            <p role="status">{feedback}</p>
            <motion.button type="submit" className="primary preferences-save" disabled={saving} whileTap={{ opacity: 0.8 }}>
              {saving ? "Saving…" : onSaved ? "Save and continue" : "Save preferences"} <ArrowRight size={18} aria-hidden="true" />
            </motion.button>
          </div>
        </form>
      )}
      {!profile && <p role="status">{feedback || "Loading preferences…"}</p>}
    </section>
  );
}
