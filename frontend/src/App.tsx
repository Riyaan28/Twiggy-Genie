import { Home, Settings, OrderDetail, EvaluationConsole } from "./Screens";
import { Preferences, Checkout } from "./Shopping";
import { useEffect, useRef, useState } from "react";
import { BrowserRouter, Link, Navigate, Route, Routes, useParams } from "react-router-dom";
import type { components } from "./types/types.gen";
import { api } from "./services/api";

type Restaurant = components["schemas"]["RestaurantView"];
type Menu = components["schemas"]["MenuView"];
const cities = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"];

function GuestGroup() {
  const { invite = "" } = useParams();
  const [name, setName] = useState("");
  const [diet, setDiet] = useState("");
  const [allergens, setAllergens] = useState("");
  const [secret, setSecret] = useState(() => sessionStorage.getItem("group:" + invite) || "");
  const [status, setStatus] = useState<{status:string; total:number; participants:string[]; item_count:number} | null>(null);
  const [dishes, setDishes] = useState<{id:string; name:string; price:number; allergens:string[]; veg_type:string}[]>([]);
  const [error, setError] = useState("");
  useEffect(() => {
    api<{dishes:typeof dishes}>("/api/g/"+invite+"/menu","").then(data=>setDishes(data.dishes)).catch(cause=>setError(String(cause)));
    const events = new EventSource("/api/g/" + encodeURIComponent(invite) + "/events");
    for (const name of ["group_updated", "group_locked", "group_ordered", "group_cancelled", "tick", "done"]) {
      events.addEventListener(name, event => {
        setStatus(JSON.parse((event as MessageEvent).data));
        setError("");
        if (name === "done") events.close();
      });
    }
    events.onerror = () => setError("Group updates are temporarily unavailable.");
    return () => events.close();
  }, [invite]);
  async function join() {
    try {
      const joined = await api<{participant_secret:string}>("/api/g/"+invite+"/join","",{method:"POST",body:JSON.stringify({display_name:name,diet:diet||null,allergens:allergens.split(",").map(x=>x.trim()).filter(Boolean)})});
      sessionStorage.setItem("group:"+invite,joined.participant_secret);
      setSecret(joined.participant_secret);
      setError("");
    } catch (cause) { setError(String(cause)); }
  }
  return <section className="page"><h1>Join a group order</h1><p>{status?.status} · {status?.participants.join(", ") || "No guests yet"} · {status?.item_count || 0} items · ₹{status?.total || 0}</p>{!secret ? <div><label>Your name<input value={name} onChange={e=>setName(e.target.value)} /></label><label>Diet<select value={diet} onChange={e=>setDiet(e.target.value)}><option value="">No preference</option><option value="veg">Vegetarian</option><option value="egg">Egg</option><option value="nonveg">Non vegetarian</option></select></label><label>Allergens, comma separated<input value={allergens} onChange={e=>setAllergens(e.target.value)} /></label><button disabled={!name.trim()} onClick={()=>void join()}>Join order</button></div> : <div className="cards">{dishes.map(dish=><article key={dish.id}><h3>{dish.name}</h3><p>₹{dish.price} · {dish.veg_type}</p><p>{dish.allergens.join(", ") || "No declared allergens"}</p><button disabled={status?.status!=="OPEN"} onClick={()=>void api("/api/g/"+invite+"/items","",{method:"POST",headers:{"X-Participant-Secret":secret},body:JSON.stringify({dish_id:dish.id,quantity:1})}).then(()=>setError("")).catch(cause=>setError(String(cause)))}>Add to group</button></article>)}</div>}<p role="alert">{error}</p></section>;
}

function GroupHost({token, id}: {token:string; id:string}) {
  const [group,setGroup]=useState<components["schemas"]["GroupView"]|null>(null);
  useEffect(()=>{const refresh=()=>void api<components["schemas"]["GroupView"]>("/api/groups/"+id,token).then(setGroup);refresh();const timer=setInterval(refresh,5000);return ()=>clearInterval(timer);},[id,token]);
  return <section><h3>Group order</h3><p>{group?.status} · {group?.participants.length || 0} participants · ₹{group?.total || 0}</p>{group?.participants.map(person=><article key={person.participant_id}><h4>{person.display_name} {person.checked ? "✓" : ""}</h4>{person.items.map(item=><p key={item.dish_id}>{item.name} · {item.quantity} × ₹{item.unit_price}</p>)}<strong>₹{person.subtotal}</strong></article>)}</section>;
}

function Suggestions({ token }: { token: string }) {
  const [data, setData] = useState<{items: {dish: {id: string; name: string; price: number}; restaurant: {id:string; name: string}; reason_codes: string[]}[]; context: {time_bucket?: string; weather_class?: string | null; temperature_c?: number | null}} | null>(null);
  useEffect(() => { api<typeof data>("/api/suggestions?limit=3", token).then(setData).catch(() => setData(null)); }, [token]);
  const [feedback,msg] = useState("");
  if (!data) return null;
  return <section aria-label="Suggestions"><h3>Suggestions for you</h3><p>{data.context.time_bucket}{data.context.weather_class ? ` · ${data.context.weather_class} · ${data.context.temperature_c ?? ""}°C` : " · Weather unavailable"}</p>{!data.items.length && <p>Nothing open matches your dietary profile right now.</p>}<div className="cards">{data.items.map(item =>
    <article key={item.dish.id}><Link to={"/restaurants/"+item.restaurant.id}>{item.dish.name}</Link><p>{item.restaurant.name} · ₹{item.dish.price}</p><button onClick={()=>void api("/api/cart/items",token,{method:"POST",body:JSON.stringify({dish_id:item.dish.id,quantity:1})}).then(()=>msg(item.dish.name+" added to cart.")).catch(e=>msg(String(e)))}>Add to cart</button></article>)}</div><p role="status">{feedback}</p></section>;
}

function Browse({ token }: { token: string }) {
  const [configured,ready]=useState(false);
  const [city, setCity] = useState("");
  const [cuisine, setCuisine] = useState("");
  const [query, setQuery] = useState("");
  const [vegOnly, setVegOnly] = useState(false);
  const [price, setPrice] = useState("");
  const [spice, setSpice] = useState("");
  const [results, setResults] = useState<Restaurant[]>([]);
  const [warning, setWarning] = useState("");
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
    const params = new URLSearchParams({ city, limit: "25" });
    if (cuisine) params.set("cuisine", cuisine);
    if (query) params.set("dish_query", query);
    if (vegOnly) params.set("veg_only", "true");
    if (price) params.set("max_price", price);
    if (spice) params.set("spice_min", spice);
    api<{ restaurants: Restaurant[]; warnings: string[] }>("/api/restaurants?" + params, token, { signal: controller.signal })
      .then(data => { setResults(data.restaurants); setWarning(data.warnings.join(", ")); })
      .catch(error => { if (!controller.signal.aborted) setWarning(String(error)); });
    return () => controller.abort();
  }, [city, cuisine, query, vegOnly, price, spice, token]);
  return <section className="page"><div className="page-heading"><div><p className="eyebrow">DISCOVER YOUR NEXT MEAL</p><h1>Find something delicious</h1><p className="muted">Personalised picks filtered for your preferences.</p></div><Link className="primary action-link" to="/genie">Ask Genie <span>↗</span></Link></div>
    {configured && <Suggestions token={token} />}
    <div className="filter-panel"><label>Location <select value={city} onChange={e => setCity(e.target.value)}>{cities.map(c => <option key={c}>{c}</option>)}</select></label>
    <label>Cuisine <select value={cuisine} onChange={e => setCuisine(e.target.value)}><option value="">All cuisines</option>
      {["South Indian","Chinese","Street Food","Healthy","North Indian","Seafood","Biryani","Desserts"].map(c => <option key={c}>{c}</option>)}</select></label>
    <label>Search dishes <input placeholder="Try biryani, dosa..." value={query} onChange={e => setQuery(e.target.value)} maxLength={60} /></label>
    <label>Budget up to ₹ <input type="number" min="1" placeholder="Any" value={price} onChange={e => setPrice(e.target.value)} /></label>
    <label>Spice <select value={spice} onChange={e => setSpice(e.target.value)}><option value="">Any level</option>
      {[0,1,2,3,4,5].map(n => <option key={n} value={n}>{n} / 5</option>)}</select></label><label className="check-label"><input type="checkbox" checked={vegOnly} onChange={e => setVegOnly(e.target.checked)} /> Vegetarian only</label></div>
    {warning && <p role="status">{warning}</p>}
    <div className="results-heading"><h2>{results.length} restaurants near you</h2><span className="muted">Open now · Sorted for you</span></div><div className="cards restaurant-grid">{results.map(r => <article className="restaurant-card" key={r.id}><div className="restaurant-art">{r.cuisine?.slice(0, 1) || "T"}</div><div className="restaurant-card-body"><div className="card-meta"><span>{r.cuisine}</span><span className="rating">★ {r.rating}</span></div><h3><Link to={"/restaurants/" + r.id}>{r.name}</Link></h3><p>{r.description}</p><div className="card-footer"><span>{r.travel_minutes} min away</span><Link to={"/restaurants/" + r.id}>View menu →</Link></div></div></article>)}</div>
  </section>;
}

function MenuPage({ token }: { token: string }) {
  const { id } = useParams();
  const [menu, setMenu] = useState<Menu | null>(null);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [eligibleOnly, setEligibleOnly] = useState(false);
  const [cartMessage, setCartMessage] = useState("");
  const [addingDish, setAddingDish] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    const params = new URLSearchParams();
    if (query) params.set("q", query);
    if (eligibleOnly) params.set("eligible_only", "true");
    api<Menu>("/api/restaurants/" + encodeURIComponent(id ?? "") + "/menu?" + params, token, { signal: controller.signal })
      .then(setMenu).catch(e => { if (!controller.signal.aborted) setError(String(e)); });
    return () => controller.abort();
  }, [id, token, query, eligibleOnly]);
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
    setCartMessage("");
    try {
      if (participant) await api("/api/g/"+invite+"/items","",{method:"POST",headers:{"X-Participant-Secret":participant},body:JSON.stringify({dish_id:dishId,quantity:1})});
      else await api("/api/cart/items", token, { method: "POST", body: JSON.stringify({ dish_id: dishId, quantity: 1, mode: "add" }) });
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
  return <section><Link to="/restaurants">Back to restaurants</Link>{error && <p role="alert">{error}</p>}
    {!participant && <button onClick={()=>void groupAction()}>{invite?"Join group order":"Order with friends"}</button>}
    {host && <><label>Share this group link<input readOnly value={location.origin+"/group/"+invite} onFocus={e=>e.target.select()}/></label><GroupHost token={token} id={host}/><Checkout token={token} group={host}/></>}
    <label>Find dish <input value={query} maxLength={60} onChange={e => setQuery(e.target.value)} /></label>
    <label className="check-label"><input type="checkbox" checked={eligibleOnly} onChange={e => setEligibleOnly(e.target.checked)} /> Show only dishes that match my dietary preferences</label>
    {menu && <><h2>{menu.restaurant.name}</h2>{cartMessage && <p className="cart-feedback" role="status">{cartMessage}</p>}<div className="cards">{groupedDishes.map(group => { const d = group[0]; return (
      <article key={d.id}><h3>{d.name}</h3><p>₹{d.price} · {d.eta_minutes} min · Spice {d.spice_level}/5</p>
        <p>{d.eligible ? "Suits your profile" : d.blocked_by.map(b => b.allergen ? "Contains "+b.allergen : b.code === "DIET_BLOCKED" ? "Outside your selected diet" : b.code.toLowerCase().replaceAll("_"," ")).join(", ")}</p>
        <p>{d.allergens.join(", ") || "No declared allergens"}{group.length > 1 && <small className="variant-note"> · {group.length} menu variants grouped</small>}</p><button className="primary dish-add" disabled={!d.eligible || !!addingDish || (!!invite && !participant)} onClick={() => void addToCart(d.id)}>{addingDish === d.id ? "Adding…" : d.eligible ? (participant ? "Add to group order" : "Add to cart") : "Not eligible"}</button></article>); })}</div></>}</section>;
}

type DishCard = {dish_id?: string; name?: string; restaurant_name?: string; price?: number; eta_minutes?: number; veg_type?: string; allergens?: string[]; spice_level?: number; rating?: number; prep_minutes?: number};
function GeniePage({ token }: { token: string }) {
  const [conversationId, setConversationId] = useState(() => sessionStorage.getItem("genie-thread") || "");
  const [text, setText] = useState("");
  const [languageHint, setLanguageHint] = useState<"auto" | "en" | "hi" | "hinglish">(() => {const saved=sessionStorage.getItem("genie-language");return saved==="hi" || saved==="hinglish" || saved==="en" ? saved : "auto";});
  const [messages, setMessages] = useState<{role: string; content: string; cards?:DishCard[]}[]>([]);

  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [gatePending, setGatePending] = useState(false);
  const [listening, setListening] = useState(false);
  const [voiceSupported, setVoiceSupported] = useState(false);
  const [voiceError, setVoiceError] = useState("");
  const [inputMode, setInputMode] = useState<"text" | "voice">("text");
  const transcriptConfidence = useRef<number | null>(null);
  const [autoSendVoice, setAutoSendVoice] = useState(
    () => localStorage.getItem("genie-voice-auto-send") === "true",
  );
  const [voiceDisclosure, setVoiceDisclosure] = useState(() => localStorage.getItem("voice-disclosure") === "shown");
  const [speakReplies, setSpeakReplies] = useState(false);
  const [highValue, setHighValue] = useState(false);
  const [requiresHighValue, setRequiresHighValue] = useState(false);
  const turnAbort = useRef<AbortController | null>(null);
  const chatRef = useRef<HTMLDivElement>(null);
  useEffect(()=>{const box=chatRef.current;if(box)box.scrollTop=box.scrollHeight;},[messages]);
  useEffect(()=>{
    const thread=sessionStorage.getItem("genie-thread"); if(!thread)return;
    const controller=new AbortController();
    api<{role:string;content:string;meta?:{cards?:DishCard[]}}[]>("/api/conversations/"+thread+"/messages",token,{signal:controller.signal}).then(rows=>{
      setMessages(rows.map(m=>({role:m.role==="user"?"You":"Genie",content:m.content,cards:m.meta?.cards?.filter(c=>c.dish_id)})));

    }).catch(()=>{});
    api<{pending_preview?:{preview?:{total?:number;requires_high_value_ack?:boolean}}}>("/api/conversations/"+thread,token,{signal:controller.signal}).then(data=>{
      if(data.pending_preview?.preview){setGatePending(true);setRequiresHighValue(!!data.pending_preview.preview.requires_high_value_ack);setNotice(`Review the pending order of ₹${data.pending_preview.preview.total ?? ""} before approving.`);}
    }).catch(()=>{});
    return ()=>controller.abort();
  },[token]);
  const recognitionRef = useRef<SpeechRecognition | null>(null);
  const shouldListenRef = useRef(false);
  const restartTimerRef = useRef<number | null>(null);
  const networkRetryCountRef = useRef(0);
  useEffect(() => {
    setVoiceSupported(Boolean(window.SpeechRecognition || window.webkitSpeechRecognition));
    return () => {
      shouldListenRef.current = false;
      networkRetryCountRef.current = 0;
      if (restartTimerRef.current !== null) window.clearTimeout(restartTimerRef.current);
      recognitionRef.current?.abort();
      recognitionRef.current = null;
    };
  }, []);
  function listen() {
    if (!voiceDisclosure) {
      setVoiceDisclosure(true);
      localStorage.setItem("voice-disclosure", "shown");
      setVoiceError("Voice recognition may use your browser's speech service. Review the transcript before sending.");
      return;
    }
    const activeRecognition = recognitionRef.current;
    if (activeRecognition) {
      shouldListenRef.current = false;
      networkRetryCountRef.current = 0;
      if (restartTimerRef.current !== null) {
        window.clearTimeout(restartTimerRef.current);
        restartTimerRef.current = null;
      }
      recognitionRef.current = null;
      activeRecognition.stop();
      setListening(false);
      return;
    }

    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRecognition) return;
    const recognition = new SpeechRecognition();
    recognitionRef.current = recognition;
    shouldListenRef.current = true;
    networkRetryCountRef.current = 0;
    setVoiceError("");
    recognition.lang = languageHint === "hi" ? "hi-IN" : "en-IN";
    recognition.continuous = true;
    recognition.interimResults = true;
    recognition.onstart = () => setListening(true);
    recognition.onerror = event => {
      if (event.error === "no-speech") {
        networkRetryCountRef.current = 0;
        return;
      }
      if (event.error === "aborted") return;
      if (event.error === "network" && shouldListenRef.current) {
        networkRetryCountRef.current += 1;
        if (networkRetryCountRef.current <= 3) {
          setVoiceError("Voice connection interrupted. Reconnecting…");
          return;
        }
      }
      shouldListenRef.current = false;
      recognitionRef.current = null;
      setListening(false);
      const messages: Record<string, string> = {
        "not-allowed": "Microphone access is blocked. Allow microphone access for this site and try again.",
        "service-not-allowed": "Microphone access is blocked. Allow microphone access for this site and try again.",
        "audio-capture": "No microphone was found. Connect a microphone and try again.",
        network: "Voice recognition is unavailable. Check your internet connection and try again.",
        "language-not-supported": "Voice recognition does not support the selected language.",
      };
      setVoiceError(
        messages[event.error] ?? `Voice recognition stopped (${event.error}). Check microphone access and try again.`,
      );
    };
    transcriptConfidence.current = null;
    let finalTranscript = "";
    recognition.onresult = event => {
      let interimTranscript = "";
      for (let index = event.resultIndex; index < event.results.length; index++) {
        const result = event.results[index];
        if (result.isFinal) {
          finalTranscript += `${result[0].transcript} `;
          transcriptConfidence.current = Math.min(
            transcriptConfidence.current ?? 1, result[0].confidence ?? 0,
          );
        }
        else interimTranscript += result[0].transcript;
      }
      const transcript = `${finalTranscript}${interimTranscript}`.trim();
      if (transcript) {
        networkRetryCountRef.current = 0;
        setVoiceError("");
        setText(transcript);
        setInputMode("voice");
        if (autoSendVoice && !interimTranscript && !/\p{N}/u.test(transcript)
          && (transcriptConfidence.current ?? 0) >= 0.6) {
          shouldListenRef.current = false;
          recognition.stop();
          void send(undefined, transcript);
        }
      }
    };
    recognition.onend = () => {
      if (recognitionRef.current !== recognition) return;
      if (!shouldListenRef.current) {
        recognitionRef.current = null;
        setListening(false);
        return;
      }
      const restartDelay = networkRetryCountRef.current
        ? 500 * 2 ** (networkRetryCountRef.current - 1)
        : 250;
      restartTimerRef.current = window.setTimeout(() => {
        restartTimerRef.current = null;
        if (recognitionRef.current !== recognition || !shouldListenRef.current) return;
        try {
          recognition.start();
        } catch {
          shouldListenRef.current = false;
          recognitionRef.current = null;
          setListening(false);
          setVoiceError("Voice recognition stopped unexpectedly. Please try again.");
        }
      }, restartDelay);
    };
    try {
      recognition.start();
    } catch {
      shouldListenRef.current = false;
      recognitionRef.current = null;
      setListening(false);
      setVoiceError("Could not start voice recognition. Check microphone access and try again.");
    }
  }
  async function send(decision?: "approve" | "decline", voiceTranscript?: string) {
    const mode = voiceTranscript === undefined ? inputMode : "voice";
    if (!decision && mode === "voice" && (transcriptConfidence.current ?? 0) < 0.6) {
      setNotice(`I heard: “${text}”. Review it and press Send again to confirm.`);
      if (!gatePending) setInputMode("text");
      return;
    }
    if (decision) setGatePending(false);
    const outgoingText = voiceTranscript ?? text;
    if (!decision && !outgoingText.trim()) return;
    setBusy(true);
    if (!decision) {
      setMessages(current => [...current, {role: "You", content: outgoingText}]);
    }
    try {
      let id = conversationId;
      if (!id) {
        const created = await api<{id: string}>("/api/conversations", token, {
          method: "POST", body: JSON.stringify({title: "Genie chat"}),
        });
        id = created.id;
        sessionStorage.setItem("genie-thread",id); setConversationId(id);
      }
      const controller = new AbortController();
      turnAbort.current = controller;
      const response = await fetch(`/api/conversations/${id}/turns`, {
        method: "POST",
        signal: controller.signal,
        headers: {"Authorization": `Bearer ${token}`, "Content-Type": "application/json"},
        body: JSON.stringify(decision ? {decision} : {
          text: outgoingText,
          ...(languageHint !== "auto" ? {language_hint: languageHint} : {}),
          input_mode: mode,
          ...(mode === "voice" ? {transcript_confidence: transcriptConfidence.current ?? 0} : {}),
        }),
      });
      if (!response.ok) {
        let message = `Genie couldn't respond (${response.status})`;
        try { const body = await response.json() as {error?: {message?: string}}; message = body.error?.message || message; } catch { /* stream error */ }
        throw new Error(message);
      }
      const reader = response.body?.getReader();
      if (!reader) throw new Error("Streaming is unavailable");
      const decoder = new TextDecoder();
      let buffer = "";
      let receivingReply = false;
      let spokenReply = "";
      while (true) {
        const chunk = await reader.read();
        if (chunk.done) break;
        buffer += decoder.decode(chunk.value, {stream: true});
        const events = buffer.split("\n\n");
        buffer = events.pop() ?? "";
        for (const event of events) {
          const data = event.split("data: ")[1];
          if (!data) continue;
          const payload = JSON.parse(data) as {text?: string; preview?: {total?: number}; cards?: DishCard[]};
          if (payload.text) {
            setMessages(current => receivingReply && current.at(-1)?.role === "Genie"
              ? [...current.slice(0,-1), {...current[current.length-1], content: current[current.length-1].content + payload.text}]
              : [...current, {role: "Genie", content: payload.text!}]);
            receivingReply = true;
            spokenReply += payload.text;
          }
          if (event.startsWith("event: done") && spokenReply && speakReplies && "speechSynthesis" in window) window.speechSynthesis.speak(new SpeechSynthesisUtterance(spokenReply));
          if (payload.preview) {
            const total = payload.preview.total ?? "";
            setRequiresHighValue(Number(total) > 2000);
            setHighValue(false);
            setMessages(current => [...current, {role: "Preview", content: `Total ₹${total}. Approve?`}]);
          }
          if (payload.cards) setMessages(rows=>rows.map((m,i)=>i===rows.length-1?{...m,cards:payload.cards?.filter(c=>c.dish_id)}:m));
          if (event.startsWith("event: interrupt")) { setGatePending(true); setNotice("Review the preview, then approve or decline."); }
          if (event.startsWith("event: tool_call")) setMessages(current => [...current, {role: "Tool", content: "Checking your request…"}]);
        }
      }
      if (!decision) {
        setText("");
        setInputMode("text");
      }
    } catch (error) {
      setMessages(current => [...current, {role: "Error", content: String(error)}]);
    } finally { turnAbort.current = null; setBusy(false); }
  }
  async function addCard(dishId: string) {
    await api("/api/cart/items", token, {method: "POST", body: JSON.stringify({dish_id: dishId, quantity: 1, mode: "add"})});
  }
  return <section className="genie page"><div className="genie-heading"><div><p className="eyebrow">YOUR PERSONAL FOOD ASSISTANT</p><h1>What are we eating?</h1><p className="muted">Tell me what you are craving and I will find the right fit.</p></div><span className="status-dot">Online</span></div><div className="chat" ref={chatRef}>{messages.length === 0 && <div className="empty-chat"><span className="genie-orb">✦</span><strong>Hi, I’m Genie</strong><span>Try “Find me a light dinner under ₹500”</span></div>}{messages.map((message, index) =>
    <div key={index}><p className={message.role === "You" ? "message-you" : "message-genie"} key={`${message.role}-${index}`}><strong>{message.role}:</strong> {message.content}</p>{!!message.cards?.length && <div className="genie-cards">{message.cards.map(card => <article key={card.dish_id}><strong>{card.name}</strong><small>Item {card.dish_id}</small><span>{card.restaurant_name}</span><span>₹{card.price} · {card.eta_minutes} min</span><span>{card.veg_type} · Spice {card.spice_level}/5 · ★ {card.rating}</span><span>Prep {card.prep_minutes} min · Allergens: {card.allergens?.join(", ") || "None declared"}</span>{card.dish_id && <button onClick={() => void addCard(card.dish_id!).then(()=>setNotice("Added to cart.")).catch(e=>setNotice(String(e)))}>Add to cart</button>}</article>)}</div>}</div>)}</div>
    {notice && <p className="approval-note" role="status">{notice}</p>}
    <label>Reply language <select value={languageHint} onChange={event => {setLanguageHint(event.target.value as typeof languageHint);sessionStorage.setItem("genie-language",event.target.value);}}>
      <option value="auto">Auto</option><option value="en">English</option><option value="hi">हिन्दी</option><option value="hinglish">Hinglish</option>
    </select></label>
    <label className="check-label"><input type="checkbox" checked={speakReplies} onChange={event=>setSpeakReplies(event.target.checked)} /> Speak Genie replies</label>
    {voiceSupported && <label className="check-label"><input type="checkbox" checked={autoSendVoice} onChange={event => {
      setAutoSendVoice(event.target.checked);
      localStorage.setItem("genie-voice-auto-send", String(event.target.checked));
    }} /> Automatically send clear voice transcripts without numbers</label>}
    <form onSubmit={event => { event.preventDefault(); void send(); }}>
      <input aria-label="Message" value={text} onChange={event => setText(event.target.value)} maxLength={2000}
        placeholder={listening ? "Listening…" : "Ask Genie what to eat"} disabled={busy} />{voiceSupported && <button type="button" className={listening ? "mic-button listening" : "mic-button"} onClick={listen} disabled={busy} aria-label={listening ? "Stop voice input" : "Speak your request"}>{listening ? "●" : "🎙"}</button>}{busy ? <button type="button" onClick={()=>turnAbort.current?.abort()}>Stop</button> : <button disabled={!text.trim()}>Send</button>}
    </form>{voiceError && <p role="alert">{voiceError}</p>}<div className="confirm-bar">{gatePending && <><span>Ready to place this order?</span>{requiresHighValue && <label><input type="checkbox" checked={highValue} onChange={event=>setHighValue(event.target.checked)} /> I acknowledge this order exceeds ₹2,000</label>}<button onClick={() => void send("approve")} disabled={busy || (requiresHighValue && !highValue)}>Approve</button><button onClick={() => void send("decline")} disabled={busy}>Decline</button></>}</div></section>;
}

function OrdersPage({ token }: { token: string }) {
  const [orders, setOrders] = useState<components["schemas"]["OrderView"][]>([]);
  const [selected, setSelected] = useState("");
  const [status, setStatus] = useState("");
  useEffect(() => { api<{orders: typeof orders}>("/api/orders", token).then(data => { setOrders(data.orders); setSelected(data.orders[0]?.order_no ?? ""); }).catch(() => setOrders([])); }, [token]);
  useEffect(() => {
    if (!selected) return;
    let stopped = false; let delay = 1000; let lastEventId = "";
    async function connect() {
      try {
        const response = await fetch(`/api/orders/${selected}/events`, {headers: {Authorization: `Bearer ${token}`, Accept: "text/event-stream", ...(lastEventId ? {"Last-Event-ID":lastEventId} : {})}});
        if (!response.ok || !response.body) throw new Error("Order stream failed");
        const reader = response.body.getReader(); const decoder = new TextDecoder(); let buffer = ""; delay = 1000;
        while (!stopped) { const chunk = await reader.read(); if (chunk.done) break; buffer += decoder.decode(chunk.value); const events = buffer.split("\n\n"); buffer = events.pop() ?? ""; for (const event of events) { const id = event.match(/^id: (.+)$/m)?.[1]; if (id) lastEventId=id; const line = event.split("data: ")[1]; if (line) { const data = JSON.parse(line) as {status?: string}; if (data.status) setStatus(data.status); } if(event.includes("event: done")){stopped=true;break;} } }
      } catch { if (!stopped) { await new Promise(resolve => setTimeout(resolve, delay)); delay = Math.min(delay * 2, 30000); void connect(); } }
    }
    void connect(); return () => { stopped = true; };
  }, [selected, token]);
  const [tab,choose]=useState("Active"), [reason,explain]=useState(""), [feedback,msg]=useState("");
  return <section className="page"><h1>Orders</h1><nav>{["Active","Previous","Cancelled"].map(t=><button key={t} aria-pressed={tab===t} onClick={()=>choose(t)}>{t}</button>)}</nav>
  {orders.filter(o=>tab===(o.status==="CANCELLED"?"Cancelled":o.status==="DELIVERED"?"Previous":"Active")).map(o=><article key={o.order_id}><button onClick={()=>{setSelected(o.order_no);setStatus("");explain("");}}>{o.order_no}</button><h3>{o.restaurant.name}</h3><p>{new Date(o.placed_at).toLocaleString()} · {o.order_no===selected && status || o.status}</p><p>{o.items.map(i=>i.quantity+" × "+i.name).join(", ")} · ₹{o.total}</p>
  {o.order_no===selected && o.cancellable && <form onSubmit={async e=>{e.preventDefault();try{const updated=await api<typeof o>("/api/orders/"+o.order_id+"/cancel",token,{method:"POST",body:JSON.stringify({reason})});setOrders(rows=>rows.map(row=>row.order_id===o.order_id?updated:row));setStatus("");choose("Cancelled");}catch(e){msg(String(e));}}}><label>Cancellation reason<input required maxLength={300} value={reason} onChange={e=>explain(e.target.value)}/></label><button>Cancel order</button></form>}</article>)}<p role="status">{feedback}</p></section>;
}

function Workspace() {
  const [token, setToken] = useState(() => { try { return sessionStorage.getItem("twiggy-token") ?? ""; } catch { return ""; } });
  useEffect(()=>{const clear=()=>setToken("");window.addEventListener("twiggy-signout",clear);return ()=>window.removeEventListener("twiggy-signout",clear);},[]);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [signup, setSignup] = useState(false);
  const [error, setError] = useState("");
  const [dark, setDark] = useState(() => localStorage.getItem("twiggy-theme") === "dark");
  useEffect(() => { document.documentElement.dataset.theme = dark ? "dark" : "light"; localStorage.setItem("twiggy-theme", dark ? "dark" : "light"); }, [dark]);
  const [setup,showSetup]=useState(false);
  useEffect(()=>{let active=true;if(token)api<{profile:{city?:string;diet?:string}}>("/api/me/profile",token).then(r=>{if(active)showSetup(!r.profile.city || !r.profile.diet);}).catch(()=>{});return ()=>{active=false};},[token]);
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    try {
      const result = await api<{token: string}>("/api/auth/" + (signup ? "signup" : "login"), "", {
        method: "POST", body: JSON.stringify({ email, password, ...(signup ? { name } : {}) })
      });
      try { sessionStorage.setItem("twiggy-token", result.token); } catch { /* memory remains available */ }
      setToken(result.token); setPassword(""); setError("");
    } catch (e) { setError(String(e)); }
  }
  async function logout() {
    try { await api("/api/auth/logout", token, { method: "POST" }); } finally {
      try { sessionStorage.removeItem("twiggy-token"); sessionStorage.removeItem("genie-thread"); sessionStorage.removeItem("genie-language"); } catch { /* unavailable */ }
      setToken("");
    }
  }
  return <main className="shell"><header><Link className="brand" to="/"><span className="brand-mark">✦</span><span role="heading" aria-level={1} aria-label="Twiggy Genie">Twiggy <em>Genie</em></span></Link><div className="header-actions"><button className="theme-toggle" onClick={() => setDark(value => !value)} aria-label="Toggle dark mode">{dark ? "☀ Light" : "☾ Dark"}</button>{token && <nav><Link to="/">Home</Link> <Link to="/settings">Settings</Link> <Link to="/restaurants">Browse</Link> <Link to="/genie">Genie</Link> <Link to="/preferences">Preferences</Link> <Link to="/cart">Cart</Link> <Link to="/orders">Orders</Link> <button onClick={() => void logout().catch(() => {})}>Log out</button></nav>}</div></header>
    {!token ? <form onSubmit={e => void submit(e)}><h2>{signup ? "Create account" : "Sign in"}</h2>
      {signup && <label>Name <input required value={name} onChange={e => setName(e.target.value)} /></label>}
      <label>Email <input type="email" required value={email} onChange={e => setEmail(e.target.value)} /></label>
      <label>Password <input type="password" required minLength={signup ? 10 : 1} value={password} onChange={e => setPassword(e.target.value)} />{signup && <small>Use at least 10 characters.</small>}</label>
      <button className="primary">{signup ? "Create account" : "Sign in"}</button><button className="link-button" type="button" onClick={() => { setSignup(!signup); setError(""); }}>{signup ? "Already have an account? Sign in" : "New here? Create an account"}</button>
      {error && <p role="alert">{error}</p>}</form> :
      setup ? <dialog open aria-label="Set your food preferences"><Preferences token={token} onSaved={()=>showSetup(false)}/></dialog> : <Routes><Route path="/" element={<Home />} /><Route path="/settings" element={<Settings token={token} />} /><Route path="/orders/:id" element={<OrderDetail token={token} />} />{import.meta.env.DEV && <Route path="/evaluation" element={<EvaluationConsole token={token} />} />}<Route path="/preferences" element={<Preferences token={token} />} /><Route path="/restaurants" element={<Browse token={token} />} /><Route path="/restaurants/:id" element={<MenuPage token={token} />} /><Route path="/genie" element={<GeniePage token={token} />} /><Route path="/cart" element={<Checkout token={token} />} /><Route path="/orders" element={<OrdersPage token={token} />} />
        <Route path="*" element={<Navigate to="/restaurants" replace />} /></Routes>}
  </main>;
}

export function App() { return <BrowserRouter><Routes><Route path="/group/:invite" element={<GuestGroup />} /><Route path="*" element={<Workspace />} /></Routes></BrowserRouter>; }

