import { createSseParser } from "./sse";
import type { AgentEvent, Conversation, ConversationSummary } from "./types";

/**
 * Where the agent lives. Empty = same origin: in development, Vite forwards
 * /invocations and /ping to the local agent (see vite.config.ts).
 */
const BASE_URL: string = import.meta.env.VITE_AGENT_URL ?? "";

/** AgentCore keeps conversation memory per session id; it must be at least 33 characters. */
export function newSessionId(): string {
  return `ui-session-${crypto.randomUUID()}`;
}

export async function checkHealth(signal?: AbortSignal): Promise<boolean> {
  try {
    const res = await fetch(`${BASE_URL}/ping`, { signal });
    return res.ok;
  } catch {
    return false;
  }
}

interface AskOptions {
  question: string;
  sessionId: string;
  onEvent: (event: AgentEvent) => void;
  signal?: AbortSignal;
}

/** Ask a question and receive each step as it happens. Resolves when the stream ends. */
export async function askAgent({ question, sessionId, onEvent, signal }: AskOptions): Promise<void> {
  const res = await fetch(`${BASE_URL}/invocations`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "text/event-stream",
      "X-Amzn-Bedrock-AgentCore-Runtime-Session-Id": sessionId,
    },
    body: JSON.stringify({ prompt: question, stream: true }),
    signal,
  });

  if (!res.ok) {
    const detail = await res.text().catch(() => "");
    throw new Error(`The agent returned HTTP ${res.status}${detail ? `: ${detail}` : ""}`);
  }

  // A plain JSON reply means the request was rejected before streaming started.
  if (!(res.headers.get("content-type") ?? "").includes("text/event-stream") || !res.body) {
    onEvent(toEvent(await res.json().catch(() => null)));
    return;
  }

  const parser = createSseParser((data) => {
    let raw: unknown = null;
    try {
      raw = JSON.parse(data);
    } catch {
      raw = { error: `Unreadable event from the agent: ${data.slice(0, 120)}` };
    }
    onEvent(toEvent(raw));
  });

  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    parser.push(value);
  }
  parser.flush();
}

/**
 * Saved conversations. AgentCore Runtime exposes only /invocations, so the
 * agent takes these as actions in the request body (see app/agentcore_main.py).
 */
async function callAction<T>(action: string, sessionId: string, body: object = {}, signal?: AbortSignal): Promise<T> {
  const res = await fetch(`${BASE_URL}/invocations`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Amzn-Bedrock-AgentCore-Runtime-Session-Id": sessionId,
    },
    body: JSON.stringify({ action, ...body }),
    signal,
  });
  if (!res.ok) throw new Error(`The agent returned HTTP ${res.status}`);
  const data: unknown = await res.json();
  if (data && typeof data === "object" && "error" in data) throw new Error(String(data.error));
  return data as T;
}

export async function listConversations(sessionId: string, signal?: AbortSignal): Promise<ConversationSummary[]> {
  const data = await callAction<{ conversations: ConversationSummary[] }>("list_conversations", sessionId, {}, signal);
  return data.conversations;
}

export function getConversation(id: string, signal?: AbortSignal): Promise<Conversation> {
  return callAction<Conversation>("get_conversation", id, { conversation_id: id }, signal);
}

export async function deleteConversation(id: string): Promise<boolean> {
  const data = await callAction<{ deleted: boolean }>("delete_conversation", id, { conversation_id: id });
  return data.deleted;
}

const EVENT_TYPES = new Set(["schema", "attempt", "error", "rows", "no_sql", "summary", "failed"]);

/** Accept our own events, and turn anything else (e.g. AgentCore's error shape) into "failed". */
export function toEvent(raw: unknown): AgentEvent {
  if (raw && typeof raw === "object") {
    const obj = raw as Record<string, unknown>;
    if (typeof obj.type === "string" && EVENT_TYPES.has(obj.type)) return obj as AgentEvent;
    if ("error" in obj) return { type: "failed", message: String(obj.error) };
  }
  return { type: "failed", message: "Unexpected response from the agent." };
}
