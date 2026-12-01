import { useCallback, useEffect, useRef, useState } from "react";
import { askAgent, checkHealth, newSessionId } from "./api";
import { Composer } from "./components/Composer";
import { TurnView } from "./components/TurnView";
import { applyEvent, finishTurn, newTurn } from "./turn";
import type { AgentEvent, Turn } from "./types";

const EXAMPLES = [
  "Which 5 product categories made the most revenue in 2025?",
  "What percentage of orders were cancelled in each sales channel?",
  "How many orders were placed in each month of 2025?",
  "Who are our top 3 customers by spend on completed orders?",
];

type Health = "checking" | "online" | "offline";

export default function App() {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [sessionId, setSessionId] = useState(newSessionId);
  const [health, setHealth] = useState<Health>("checking");
  const abortRef = useRef<AbortController | null>(null);
  // Follow new output only while the reader is at the bottom; scrolling up to read pauses it.
  const followRef = useRef(true);

  const running = turns.at(-1)?.status === "running";

  useEffect(() => {
    const controller = new AbortController();
    checkHealth(controller.signal).then((ok) => setHealth(ok ? "online" : "offline"));
    return () => controller.abort();
  }, []);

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
      }
    },
    [sessionId],
  );

  const stop = () => abortRef.current?.abort();

  const newConversation = () => {
    stop();
    setTurns([]);
    setSessionId(newSessionId());
  };

  return (
    <div className="app">
      <header>
        <div>
          <h1>SQL Agent</h1>
          <p className="muted small">Ask questions about your data in plain English</p>
        </div>
        <div className="header-actions">
          <span className={`health ${health}`} title={healthTitle(health)}>
            <span className="dot" aria-hidden /> {healthLabel(health)}
          </span>
          <button type="button" className="ghost" onClick={newConversation} disabled={turns.length === 0}>
            New conversation
          </button>
        </div>
      </header>

      <main>
        {turns.length === 0 ? (
          <section className="empty">
            <h2>What would you like to know?</h2>
            <p className="muted">
              The agent reads your database schema, writes SQL, fixes its own mistakes and summarizes what it
              found. Follow-up questions keep the context.
            </p>
            {health === "offline" && (
              <p className="banner bad">
                The agent isn't reachable. Start it from the project folder with{" "}
                <code>python -m app.agentcore_main</code>, then reload this page.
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
  );
}

function explain(message: string): string {
  if (/Failed to fetch|NetworkError|ECONNREFUSED|HTTP 50[234]/i.test(message)) {
    return "Couldn't reach the agent. Is it running? Start it with: python -m app.agentcore_main";
  }
  return message;
}

function healthLabel(h: Health) {
  return h === "online" ? "Agent online" : h === "offline" ? "Agent offline" : "Connecting…";
}

function healthTitle(h: Health) {
  return h === "offline" ? "Start the agent with: python -m app.agentcore_main" : "";
}
