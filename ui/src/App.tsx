import { useCallback, useEffect, useRef, useState } from "react";
import { askAgent, checkHealth, deleteConversation, getConversation, listConversations, newSessionId } from "./api";
import { Composer } from "./components/Composer";
import { Sidebar } from "./components/Sidebar";
import { TurnView } from "./components/TurnView";
import { applyEvent, finishTurn, newTurn, replayTurn } from "./turn";
import type { AgentEvent, ConversationSummary, Turn } from "./types";

const EXAMPLES = [
  "Which 5 product categories made the most revenue in 2025?",
  "What percentage of orders were cancelled in each sales channel?",
  "How many orders were placed in each month of 2025?",
  "Who are our top 3 customers by spend on completed orders?",
];

const START_AGENT = "uv run python -m app.agentcore_main";

type Health = "checking" | "online" | "offline";

/** The open conversation lives in the address (#c=<id>), so a refresh or a bookmark reopens it. */
function idFromHash(): string | null {
  const match = /^#c=(.+)$/.exec(window.location.hash);
  return match ? decodeURIComponent(match[1]) : null;
}

function setHash(id: string | null) {
  const url = id ? `#c=${encodeURIComponent(id)}` : window.location.pathname + window.location.search;
  window.history.replaceState(null, "", url);
}

export default function App() {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [sessionId, setSessionId] = useState(() => idFromHash() ?? newSessionId());
  const [health, setHealth] = useState<Health>("checking");
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [historyError, setHistoryError] = useState<string>();
  const [showHistory, setShowHistory] = useState(false);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<string>();
  const abortRef = useRef<AbortController | null>(null);
  const sessionRef = useRef(sessionId);
  const openSeq = useRef(0); // ignores a slow load when another conversation was opened since
  // Follow new output only while the reader is at the bottom; scrolling up to read pauses it.
  const followRef = useRef(true);

  sessionRef.current = sessionId;
  const running = turns.at(-1)?.status === "running";

  const refreshHistory = useCallback(async () => {
    try {
      setConversations(await listConversations(sessionRef.current));
      setHistoryError(undefined);
    } catch {
      setHistoryError("Couldn't load saved conversations.");
    }
  }, []);

  const stop = () => abortRef.current?.abort();

  const openConversation = useCallback(async (id: string) => {
    abortRef.current?.abort();
    const seq = ++openSeq.current;
    setShowHistory(false);
    setSessionId(id);
    setHash(id);
    setTurns([]);
    setLoadError(undefined);
    setLoading(true);
    try {
      const conversation = await getConversation(id);
      if (seq !== openSeq.current) return;
      setTurns(conversation.turns.map((t, i) => replayTurn(`${id}-${i}`, t)));
      followRef.current = true;
    } catch (err) {
      if (seq !== openSeq.current) return;
      setLoadError(err instanceof Error ? err.message : String(err));
    } finally {
      if (seq === openSeq.current) setLoading(false);
    }
  }, []);

  const newConversation = useCallback(() => {
    abortRef.current?.abort();
    openSeq.current++;
    setTurns([]);
    setLoading(false);
    setLoadError(undefined);
    setShowHistory(false);
    setSessionId(newSessionId());
    setHash(null);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    checkHealth(controller.signal).then((ok) => setHealth(ok ? "online" : "offline"));
    refreshHistory();
    const fromHash = idFromHash();
    if (fromHash) openConversation(fromHash);
    return () => controller.abort();
  }, [refreshHistory, openConversation]);

  useEffect(() => {
    // Back/forward between conversations
    const onHash = () => {
      const id = idFromHash();
      if (id && id !== sessionRef.current) openConversation(id);
    };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, [openConversation]);

  useEffect(() => {
    const onScroll = () => {
      const distance = document.documentElement.scrollHeight - window.scrollY - window.innerHeight;
      followRef.current = distance < 160;
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  useEffect(() => {
    if (followRef.current) window.scrollTo({ top: document.documentElement.scrollHeight });
  }, [turns]);

  const update = (id: string, change: (t: Turn) => Turn) =>
    setTurns((all) => all.map((t) => (t.id === id ? change(t) : t)));

  const send = useCallback(
    async (question: string) => {
      const id = crypto.randomUUID();
      const controller = new AbortController();
      abortRef.current = controller;
      followRef.current = true;
      setLoadError(undefined);
      setHash(sessionId);
      setTurns((all) => [...all, newTurn(id, question)]);

      try {
        await askAgent({
          question,
          sessionId,
          signal: controller.signal,
          onEvent: (event: AgentEvent) => update(id, (t) => applyEvent(t, event)),
        });
        update(id, finishTurn);
        setHealth("online");
      } catch (err) {
        if (controller.signal.aborted) {
          update(id, (t) => (t.status === "running" ? { ...t, status: "stopped" } : t));
        } else {
          const message = err instanceof Error ? err.message : String(err);
          update(id, (t) => ({ ...t, status: "failed", error: explain(message) }));
          checkHealth().then((ok) => setHealth(ok ? "online" : "offline"));
        }
      } finally {
        if (abortRef.current === controller) abortRef.current = null;
        refreshHistory(); // the agent saved this question; show it in the history
      }
    },
    [sessionId, refreshHistory],
  );

  const remove = async (conversation: ConversationSummary) => {
    if (!window.confirm(`Delete "${conversation.title}"? This can't be undone.`)) return;
    try {
      await deleteConversation(conversation.id);
      if (conversation.id === sessionRef.current) newConversation();
      await refreshHistory();
    } catch (err) {
      setHistoryError(`Couldn't delete: ${err instanceof Error ? err.message : String(err)}`);
    }
  };

  return (
    <div className="layout">
      <Sidebar
        conversations={conversations}
        activeId={sessionId}
        open={showHistory}
        error={historyError}
        onOpen={openConversation}
        onDelete={remove}
        onClose={() => setShowHistory(false)}
      />

      <div className="app">
        <header>
          <div className="title-row">
            <button type="button" className="ghost small history-toggle" onClick={() => setShowHistory(true)}>
              History
            </button>
            <div>
              <h1>SQL Agent</h1>
              <p className="muted small">Ask questions about your data in plain English</p>
            </div>
          </div>
          <div className="header-actions">
            <span className={`health ${health}`} title={healthTitle(health)}>
              <span className="dot" aria-hidden /> {healthLabel(health)}
            </span>
            <button type="button" className="ghost" onClick={newConversation} disabled={turns.length === 0 && !loadError}>
              New conversation
            </button>
          </div>
        </header>

        <main>
          {loading ? (
            <p className="activity" role="status">
              <span className="spinner" aria-hidden /> Loading conversation…
            </p>
          ) : loadError ? (
            <section className="empty">
              <p className="banner bad">Couldn't open this conversation: {loadError}</p>
              <div>
                <button type="button" className="secondary" onClick={newConversation}>
                  Start a new conversation
                </button>
              </div>
            </section>
          ) : turns.length === 0 ? (
            <section className="empty">
              <h2>What would you like to know?</h2>
              <p className="muted">
                The agent reads your database schema, writes SQL, fixes its own mistakes and summarizes what it
                found. Follow-up questions keep the context, and every conversation is saved.
              </p>
              {health === "offline" && (
                <p className="banner bad">
                  The agent isn't reachable. Start it from the project folder with <code>{START_AGENT}</code>, then
                  reload this page.
                </p>
              )}
              <div className="examples">
                {EXAMPLES.map((q) => (
                  <button key={q} type="button" className="chip" onClick={() => send(q)}>
                    {q}
                  </button>
                ))}
              </div>
            </section>
          ) : (
            turns.map((t) => <TurnView key={t.id} turn={t} />)
          )}
        </main>

        <footer>
          <Composer running={running} onSend={send} onStop={stop} />
        </footer>
      </div>
    </div>
  );
}

function explain(message: string): string {
  if (/Failed to fetch|NetworkError|ECONNREFUSED|HTTP 50[234]/i.test(message)) {
    return `Couldn't reach the agent. Is it running? Start it with: ${START_AGENT}`;
  }
  return message;
}

function healthLabel(h: Health) {
  return h === "online" ? "Agent online" : h === "offline" ? "Agent offline" : "Connecting…";
}

function healthTitle(h: Health) {
  return h === "offline" ? `Start the agent with: ${START_AGENT}` : "";
}
