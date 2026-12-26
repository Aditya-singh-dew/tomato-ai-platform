import { useCallback, useEffect, useRef, useState } from "react";
import {
  Activity, ArrowUp, BarChart3, Check, ChevronDown, CircleHelp,
  Clock3, Code2, Cpu, ExternalLink, KeyRound, LoaderCircle, MessageSquare,
  RefreshCw, ShieldCheck, Trash2, Wifi, WifiOff, X
} from "lucide-react";
import { createChatCompletion, getDashboard, getHealth } from "./api";

const initialMessage = {
  role: "assistant",
  content: "Welcome to Tomato AI. Add your gateway key, choose a route, and send a message to test routing, fallback, caching and guardrails.",
  id: "welcome"
};

function Metric({ icon: Icon, label, value, detail }) {
  return <div className="metric-card">
    <div className="metric-top"><span>{label}</span><Icon size={16} /></div>
    <div className="metric-value">{value}</div>
    <div className="metric-detail">{detail}</div>
  </div>;
}

export default function App() {
  const [apiKey, setApiKey] = useState("");
  const [showKey, setShowKey] = useState(false);
  const [model, setModel] = useState("auto");
  const [chaos, setChaos] = useState("");
  const [messages, setMessages] = useState([initialMessage]);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [health, setHealth] = useState("checking");
  const [metrics, setMetrics] = useState(null);
  const [metricsError, setMetricsError] = useState("");
  const [error, setError] = useState("");
  const [lastMeta, setLastMeta] = useState(null);
  const [keyNotice, setKeyNotice] = useState("Key stays in memory for this tab only.");
  const messagesEndRef = useRef(null);
  const abortRef = useRef(null);

  const refreshHealth = useCallback(async () => {
    try { await getHealth(); setHealth("online"); }
    catch { setHealth("offline"); }
  }, []);

  const refreshMetrics = useCallback(async () => {
    if (!apiKey.trim()) {
      setMetricsError("Enter your gateway API key to load metrics.");
      return;
    }
    setMetricsError("");
    try {
      const controller = new AbortController();
      const data = await getDashboard(apiKey.trim(), controller.signal);
      setMetrics(data);
    } catch (e) {
      setMetricsError(e.message);
    }
  }, [apiKey]);

  useEffect(() => {
    refreshHealth();
    const id = window.setInterval(refreshHealth, 30000);
    return () => window.clearInterval(id);
  }, [refreshHealth]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, busy]);

  useEffect(() => () => abortRef.current?.abort(), []);

  function clearChat() {
    abortRef.current?.abort();
    setBusy(false);
    setMessages([{ ...initialMessage, id: `welcome-${Date.now()}` }]);
    setLastMeta(null);
    setError("");
  }

  async function sendMessage(event) {
    event?.preventDefault();
    const content = draft.trim();
    if (!content || busy) return;
    if (!apiKey.trim()) {
      setError("Add your Gateway API key in the sidebar before sending a message.");
      return;
    }

    setError("");
    setDraft("");
    const userMessage = { role: "user", content, id: crypto.randomUUID() };
    const nextMessages = [...messages.filter(m => m.id !== "welcome"), userMessage];
    setMessages(prev => [...prev, userMessage]);
    setBusy(true);

    const controller = new AbortController();
    abortRef.current = controller;
    const started = performance.now();

    try {
      const data = await createChatCompletion({
        apiKey: apiKey.trim(),
        model,
        messages: nextMessages.map(({ role, content }) => ({ role, content })),
        chaos,
        signal: controller.signal
      });
      const reply = data?.choices?.[0]?.message?.content;
      if (typeof reply !== "string" || !reply.trim()) {
        throw new Error("The gateway response did not contain choices[0].message.content.");
      }
      const assistantMessage = { role: "assistant", content: reply, id: crypto.randomUUID() };
      setMessages(prev => [...prev, assistantMessage]);
      setLastMeta({
        model: data.model || model,
        ms: Math.round(performance.now() - started),
        tokens: data.usage?.total_tokens ?? "—"
      });
      refreshMetrics();
    } catch (e) {
      if (e.name !== "AbortError") setError(e.status === 401 || e.status === 403
        ? "Authentication failed. Check that your gateway API key is valid."
        : e.message);
    } finally {
      setBusy(false);
      if (abortRef.current === controller) abortRef.current = null;
    }
  }

  const spend = metrics?.total_spend_inr;
  const spendLabel = Number.isFinite(Number(spend)) ? `₹${Number(spend).toFixed(2)}` : "—";

  return <div className="app-shell">
    <aside className="sidebar">
      <div className="brand-row">
        <div className="tomato-mark">🍅</div>
        <div><div className="brand-name">Tomato AI</div><div className="brand-caption">GATEWAY CONSOLE</div></div>
        <span className={`status-dot ${health}`} title={`Gateway ${health}`} />
      </div>

      <div className="side-label">CONFIGURATION</div>
      <section className="panel config-panel">
        <label htmlFor="apiKey">Gateway API key</label>
        <div className="key-wrap">
          <KeyRound size={15} />
          <input id="apiKey" type={showKey ? "text" : "password"} value={apiKey}
            onChange={e => setApiKey(e.target.value)} placeholder="Paste TOMATO_API_KEY"
            autoComplete="off" spellCheck="false" />
          <button className="icon-button" type="button" onClick={() => setShowKey(v => !v)} aria-label={showKey ? "Hide API key" : "Show API key"}>
            {showKey ? <X size={15}/> : <span className="show-text">SHOW</span>}
          </button>
        </div>
        <p className="hint">{keyNotice}</p>

        <label htmlFor="model">Route / model</label>
        <div className="select-wrap"><Cpu size={15}/><select id="model" value={model} onChange={e => setModel(e.target.value)}>
          <option value="auto">Auto · Smart fallback</option>
          <option value="gemini">Gemini</option>
          <option value="openai">OpenAI</option>
        </select><ChevronDown size={14}/></div>

        <label htmlFor="chaos">Chaos testing</label>
        <div className="select-wrap"><Activity size={15}/><select id="chaos" value={chaos} onChange={e => setChaos(e.target.value)}>
          <option value="">Off · Normal routing</option>
          <option value="fail-provider=gemini">Fail Gemini → OpenAI fallback</option>
          <option value="fail-provider=openai">Fail OpenAI → Gemini fallback</option>
        </select><ChevronDown size={14}/></div>
        <div className="security-note"><ShieldCheck size={15}/><span>Credentials are not saved to browser storage. For production, proxy requests through your backend.</span></div>
      </section>

      <div className="side-label metrics-label">LIVE OBSERVABILITY <span>M7</span></div>
      <section className="metrics-grid">
        <Metric icon={BarChart3} label="Requests" value={metrics?.total_requests ?? "—"} detail="Total processed"/>
        <Metric icon={Clock3} label="P95 latency" value={metrics?.p95_latency_ms != null ? `${metrics.p95_latency_ms} ms` : "—"} detail="Response time"/>
        <Metric icon={Activity} label="Cache hit" value={metrics?.cache_hit_rate_percent != null ? `${metrics.cache_hit_rate_percent}%` : "—"} detail="Semantic cache"/>
        <Metric icon={BarChart3} label="Total spend" value={spendLabel} detail="INR · cumulative"/>
      </section>
      <button className="secondary-button refresh-button" onClick={refreshMetrics} disabled={!apiKey.trim()}>
        <RefreshCw size={15}/> Refresh metrics
      </button>
      {metricsError && <p className="inline-error">{metricsError}</p>}

      <div className="sidebar-spacer"/>
      <div className="sidebar-links">
        <a href="/docs" target="_blank" rel="noreferrer"><Code2 size={15}/> API documentation <ExternalLink size={12}/></a>
        <a href="/health" target="_blank" rel="noreferrer"><Wifi size={15}/> Health endpoint <ExternalLink size={12}/></a>
      </div>
      <div className="sidebar-footer"><span className="footer-pulse"/> Gateway monitor <span>·</span> M1–M8</div>
    </aside>

    <main className="main-area">
      <header className="topbar">
        <div className="topbar-title">
          <div className="mobile-mark">🍅</div>
          <div><h1>Playground</h1><p>Test your AI gateway in real time</p></div>
        </div>
        <div className="topbar-actions">
          <div className={`connection-pill ${health}`}><span/>{health === "online" ? "Gateway online" : health === "offline" ? "Gateway offline" : "Checking gateway"}</div>
          <button className="secondary-button clear-button" onClick={clearChat}><Trash2 size={15}/> Clear chat</button>
        </div>
      </header>

      <section className="chat-area">
        <div className="conversation">
          <div className="date-divider"><span/>NEW SESSION<span/></div>
          {messages.map((message, index) => <div className={`message-row ${message.role}`} key={message.id || index}>
            {message.role === "assistant" && <div className="avatar">🍅</div>}
            <div className="message-content">
              <div className="message-author">{message.role === "assistant" ? "TOMATO AI" : "YOU"}</div>
              <div className={`bubble ${message.role}`}>{message.content}</div>
              {message.role === "assistant" && index === messages.length - 1 && lastMeta &&
                <div className="message-meta">{lastMeta.model} <span>·</span> {lastMeta.ms} ms <span>·</span> {lastMeta.tokens} tokens</div>}
            </div>
            {message.role === "user" && <div className="user-avatar">YOU</div>}
          </div>)}
          {busy && <div className="message-row assistant"><div className="avatar">🍅</div><div className="message-content"><div className="message-author">TOMATO AI</div><div className="bubble typing"><LoaderCircle size={15} className="spin"/> Thinking…</div></div></div>}
          {error && <div className="error-banner"><div><strong>Request issue</strong><p>{error}</p></div><button onClick={() => setError("")} aria-label="Dismiss error"><X size={16}/></button></div>}
          <div ref={messagesEndRef}/>
        </div>
      </section>

      <footer className="composer-area">
        <form className="composer" onSubmit={sendMessage}>
          <textarea value={draft} onChange={e => setDraft(e.target.value)}
            onKeyDown={e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); sendMessage(e); } }}
            placeholder="Message Tomato AI… (Enter to send · Shift + Enter for new line)"
            rows={1} disabled={busy}/>
          <button className="send-button" type="submit" disabled={busy || !draft.trim()} aria-label="Send message">
            {busy ? <LoaderCircle size={18} className="spin"/> : <ArrowUp size={19}/>}
          </button>
        </form>
        <div className="composer-footnote"><span><ShieldCheck size={13}/> Requests are sent to your configured gateway.</span><span>Do not paste sensitive personal information.</span></div>
      </footer>
    </main>
  </div>;
}
