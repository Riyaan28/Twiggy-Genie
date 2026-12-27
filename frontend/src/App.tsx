import { HomePage } from "./components/HomePage";
import { GroupLanding, GuestGroup } from "./components/GroupOrdering";
import { BrandMark } from "./components/BrandMark";
import { GenieCart, GenieMessageIcon, GenieRecommendations, GenieReplyText, type DishCard } from "./components/GeniePresentation";
import { OrdersPage } from "./components/OrdersPage";
import { MotionConfig, motion, useReducedMotion } from "motion/react";
import { RouteMotion } from "./components/RouteMotion";
import { AuthScreen } from "./components/AuthScreen";
import { ArrowUp, Check, Mic, MicOff, SlidersHorizontal, Square } from "lucide-react";
import { AppHeader } from "./components/AppHeader";
import { Settings, OrderDetail, EvaluationConsole } from "./Screens";
import { Browse, MenuPage } from "./components/Discovery";
import { Preferences, Checkout } from "./Shopping";
import { useEffect, useRef, useState } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { api } from "./services/api";

function GeniePage({ token }: { token: string }) {
  const reduceMotion = useReducedMotion();
  const [cartRevision, refreshCart] = useState(0);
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
  useEffect(()=>{const box=chatRef.current;if(box)box.scrollTop=box.scrollHeight;},[messages, busy]);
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
    } finally { turnAbort.current = null; setBusy(false); refreshCart(value => value + 1); }
  }
  async function addCard(dishId: string) {
    await api("/api/cart/items", token, { method: "POST", body: JSON.stringify({ dish_id: dishId, quantity: 1, mode: "add" }) });
    refreshCart(value => value + 1);
  }
  async function addRecommendation(dishId: string) {
    try {
      await addCard(dishId);
      setNotice("Added to cart.");
    } catch (error) {
      setNotice(String(error));
      throw error;
    }
  }

  return <section className="page genie-workspace">
    <div className="genie-top">
      <BrandMark brand="genie" />
      <div><p className="genie-name">Genie · Your food assistant</p><h1>What are we eating?</h1></div>
      <span className="genie-session-status" role="status" data-busy={busy}>{busy ? "Responding" : gatePending ? "Approval needed" : "Ready"}</span>
    </div>
    <div className="genie-layout">
      <div className="genie-thread">
        <div className="genie-log" ref={chatRef} role="log" aria-label="Conversation" aria-busy={busy} tabIndex={0}>
          {!messages.length && <div className="genie-welcome">
            <BrandMark brand="genie" />
            <h2>Find your next meal</h2>
            <p>Tell Genie what you’re craving, or start with your budget, diet, and location.</p>
            <small>Try “Find me a light dinner under ₹500.”</small>
          </div>}
          {messages.map((message, index) => <motion.div key={index} className="genie-message"
            data-role={message.role}
            initial={reduceMotion ? false : { opacity: 0, y: 5 }}
            animate={{ opacity: 1, y: 0 }} transition={{ duration: .16 }}>
            {message.role !== "You" && <GenieMessageIcon role={message.role} />}
            <div className="genie-message-body">
              <span className="genie-message-label">{message.role === "Tool" ? "Genie is checking" : message.role === "Preview" ? "Order preview" : message.role}</span>
              <p className="genie-bubble" role={message.role === "Error" ? "alert" : undefined}>
                {message.role === "Genie" ? <GenieReplyText text={message.content} /> : message.content}
              </p>
              {Boolean(message.cards?.length) && <GenieRecommendations cards={message.cards!} onAdd={addRecommendation} />}
            </div>
          </motion.div>)}
          {busy && <div className="genie-thinking" role="status"><span className="genie-dots" aria-hidden="true"><i /><i /><i /></span> Genie is working on your request</div>}
        </div>
        <div className="genie-compose">
          {notice && <p className="genie-notice" role="status">{notice}</p>}
          {gatePending && <motion.section className="genie-approval" aria-label="Order approval"
            initial={reduceMotion ? false : { opacity: 0, y: 5 }} animate={{ opacity: 1, y: 0 }}>
            <strong>Ready to place this order?</strong>
            {requiresHighValue && <label><input type="checkbox" checked={highValue} onChange={event => setHighValue(event.target.checked)} /> I acknowledge this order exceeds ₹2,000</label>}
            <div className="genie-approval-actions">
              <button type="button" onClick={() => void send("decline")} disabled={busy}>Decline</button>
              <button type="button" className="primary" onClick={() => void send("approve")} disabled={busy || (requiresHighValue && !highValue)}><Check size={16} aria-hidden="true" /> Approve</button>
            </div>
          </motion.section>}
          <div className="genie-compose-tools">
            <label>Reply language
              <select value={languageHint} onChange={event => { setLanguageHint(event.target.value as typeof languageHint); sessionStorage.setItem("genie-language", event.target.value); }}>
                <option value="auto">Auto</option><option value="en">English</option><option value="hi">हिन्दी</option><option value="hinglish">Hinglish</option>
              </select>
            </label>
            <details className="genie-voice-settings">
              <summary><SlidersHorizontal size={16} aria-hidden="true" /> Voice settings</summary>
              <div>
                <label><input type="checkbox" checked={speakReplies} onChange={event => setSpeakReplies(event.target.checked)} /> Speak Genie replies</label>
                {voiceSupported && <label><input type="checkbox" checked={autoSendVoice} onChange={event => {
                  setAutoSendVoice(event.target.checked);
                  localStorage.setItem("genie-voice-auto-send", String(event.target.checked));
                }} /> Automatically send clear voice transcripts without numbers</label>}
              </div>
            </details>
          </div>
          <form className="genie-input" onSubmit={event => { event.preventDefault(); void send(); }}>
            <input aria-label="Message" value={text} onChange={event => setText(event.target.value)} maxLength={2000}
              placeholder={listening ? "Listening…" : "Ask Genie what to eat"} disabled={busy} />
            {voiceSupported && <button type="button" className={listening ? "mic-button listening" : "mic-button"} onClick={listen} disabled={busy}
              aria-label={listening ? "Stop voice input" : "Speak your request"}>
              {listening ? <MicOff size={18} aria-hidden="true" /> : <Mic size={18} aria-hidden="true" />}
            </button>}
            {busy ? <button type="button" className="genie-send" onClick={() => turnAbort.current?.abort()}><Square size={15} aria-hidden="true" /> Stop</button>
              : <motion.button type="submit" className="primary genie-send" disabled={!text.trim()} whileTap={{ opacity: .77 }}><ArrowUp size={18} aria-hidden="true" /> Send</motion.button>}
          </form>
          {voiceError && <p className="genie-voice-notice" role="alert">{voiceError}</p>}
        </div>
      </div>
      <GenieCart token={token} revision={cartRevision} pendingApproval={gatePending} />
    </div>
  </section>;
}

function Workspace() {
  const reduceMotion = useReducedMotion();
  const [token, setToken] = useState(() => { try { return sessionStorage.getItem("twiggy-token") ?? ""; } catch { return ""; } });
  useEffect(()=>{const clear=()=>setToken("");window.addEventListener("twiggy-signout",clear);return ()=>window.removeEventListener("twiggy-signout",clear);},[]);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [signup, setSignup] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [dark, setDark] = useState(() => localStorage.getItem("twiggy-theme") === "dark");
  useEffect(() => { document.documentElement.dataset.theme = dark ? "dark" : "light"; localStorage.setItem("twiggy-theme", dark ? "dark" : "light"); }, [dark]);
  const [setup,showSetup]=useState(false);
  useEffect(()=>{let active=true;if(token)api<{profile:{city?:string;diet?:string}}>("/api/me/profile",token).then(r=>{if(active)showSetup(!r.profile.city || !r.profile.diet);}).catch(()=>{});return ()=>{active=false};},[token]);
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (submitting) return;
    setSubmitting(true);
    setError("");
    try {
      const result = await api<{token: string}>("/api/auth/" + (signup ? "signup" : "login"), "", {
        method: "POST", body: JSON.stringify({ email, password, ...(signup ? { name } : {}) })
      });
      try { sessionStorage.setItem("twiggy-token", result.token); } catch { /* memory remains available */ }
      setToken(result.token); setSignup(false); setPassword(""); setError("");
    } catch (e) { setError(String(e)); }
    finally { setSubmitting(false); }
  }
  async function logout() {
    try { await api("/api/auth/logout", token, { method: "POST" }); } finally {
      try { sessionStorage.removeItem("twiggy-token"); sessionStorage.removeItem("genie-thread"); sessionStorage.removeItem("genie-language"); } catch { /* unavailable */ }
      setToken("");
    }
  }
  return <div className="workspace">
    <AppHeader
      signedIn={!!token}
      dark={dark}
      onThemeToggle={() => setDark(value => !value)}
      onLogout={() => void logout().catch(() => {})}
    />
    <main className="shell" id="main-content" tabIndex={-1}>
    {!token ? <AuthScreen
      signup={signup}
      email={email}
      password={password}
      name={name}
      error={error}
      submitting={submitting}
      onEmailChange={setEmail}
      onPasswordChange={setPassword}
      onNameChange={setName}
      onSwitch={() => { setSignup(!signup); setError(""); }}
      onSubmit={e => void submit(e)}
    /> :
      setup ? <motion.dialog open aria-label="Set your food preferences" initial={reduceMotion ? false : { opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.18 }}><Preferences token={token} onSaved={()=>showSetup(false)}/></motion.dialog> : <RouteMotion>{location => <Routes location={location}><Route path="/" element={<HomePage token={token} />} /><Route path="/groups" element={<GroupLanding />} /><Route path="/settings" element={<Settings token={token} />} /><Route path="/orders/:id" element={<OrderDetail token={token} />} />{import.meta.env.DEV && <Route path="/evaluation" element={<EvaluationConsole token={token} />} />}<Route path="/preferences" element={<Preferences token={token} />} /><Route path="/restaurants" element={<Browse token={token} />} /><Route path="/restaurants/:id" element={<MenuPage token={token} />} /><Route path="/genie" element={<GeniePage token={token} />} /><Route path="/cart" element={<Checkout token={token} />} /><Route path="/orders" element={<OrdersPage token={token} />} />
        <Route path="*" element={<Navigate to="/restaurants" replace />} /></Routes>}</RouteMotion>}
    </main>
  </div>;
}

export function App() { return <MotionConfig reducedMotion="user"><BrowserRouter><Routes><Route path="/group/:invite" element={<RouteMotion>{() => <GuestGroup />}</RouteMotion>} /><Route path="*" element={<Workspace />} /></Routes></BrowserRouter></MotionConfig>; }

