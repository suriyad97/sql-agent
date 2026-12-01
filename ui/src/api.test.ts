import { afterEach, describe, expect, it, vi } from "vitest";
import { askAgent, deleteConversation, getConversation, listConversations, newSessionId, toEvent } from "./api";
import type { AgentEvent } from "./types";

function streamResponse(chunks: string[], contentType = "text/event-stream"): Response {
  const encoder = new TextEncoder();
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      chunks.forEach((c) => controller.enqueue(encoder.encode(c)));
      controller.close();
    },
  });
  return new Response(body, { headers: { "content-type": contentType } });
}

afterEach(() => vi.unstubAllGlobals());

describe("askAgent", () => {
  it("streams events in order and sends the session header", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      streamResponse(['data: {"type":"schema","tables":4,"dia', 'lect":"sqlite"}\n\ndata: {"type":"summary","summary":"ok","sql":"","attempts":0}\n\n']),
    );
    vi.stubGlobal("fetch", fetchMock);

    const events: AgentEvent[] = [];
    await askAgent({ question: "Orders?", sessionId: "s".repeat(40), onEvent: (e) => events.push(e) });

    expect(events.map((e) => e.type)).toEqual(["schema", "summary"]);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/invocations");
    expect(JSON.parse(init.body)).toEqual({ prompt: "Orders?", stream: true });
    expect(init.headers["X-Amzn-Bedrock-AgentCore-Runtime-Session-Id"]).toBe("s".repeat(40));
  });

  it("turns a plain JSON rejection into a failed event", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ error: "Send a JSON body" }), { headers: { "content-type": "application/json" } }),
    ));
    const events: AgentEvent[] = [];
    await askAgent({ question: "x", sessionId: "s", onEvent: (e) => events.push(e) });
    expect(events).toEqual([{ type: "failed", message: "Send a JSON body" }]);
  });

  it("throws on HTTP errors", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("down", { status: 502 })));
    await expect(askAgent({ question: "x", sessionId: "s", onEvent: () => {} })).rejects.toThrow(/HTTP 502/);
  });
});

describe("toEvent", () => {
  it("maps AgentCore's own streaming error shape to failed", () => {
    expect(toEvent({ error: "boom", error_type: "RuntimeError" })).toEqual({ type: "failed", message: "boom" });
    expect(toEvent("nonsense").type).toBe("failed");
  });
});

describe("newSessionId", () => {
  it("meets AgentCore's 33-character minimum and is unique", () => {
    const a = newSessionId();
    expect(a.length).toBeGreaterThanOrEqual(33);
    expect(newSessionId()).not.toBe(a);
  });
});

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
}

describe("saved conversations", () => {
  it("lists them with an action on /invocations", async () => {
    const conversations = [{ id: "c1", title: "Orders?", created_at: "x", updated_at: "x", turns: 2 }];
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ conversations }));
    vi.stubGlobal("fetch", fetchMock);

    expect(await listConversations("s".repeat(40))).toEqual(conversations);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/invocations");
    expect(JSON.parse(init.body)).toEqual({ action: "list_conversations" });
    expect(init.headers["X-Amzn-Bedrock-AgentCore-Runtime-Session-Id"]).toBe("s".repeat(40));
  });

  it("opens and deletes one, using its id as the session", async () => {
    const conversation = { id: "c1", title: "Orders?", turns: [] };
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(jsonResponse(conversation))
      .mockResolvedValueOnce(jsonResponse({ deleted: true }));
    vi.stubGlobal("fetch", fetchMock);

    expect(await getConversation("c1")).toEqual(conversation);
    expect(await deleteConversation("c1")).toBe(true);
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({ action: "get_conversation", conversation_id: "c1" });
    expect(JSON.parse(fetchMock.mock.calls[1][1].body)).toEqual({ action: "delete_conversation", conversation_id: "c1" });
    expect(fetchMock.mock.calls[1][1].headers["X-Amzn-Bedrock-AgentCore-Runtime-Session-Id"]).toBe("c1");
  });

  it("throws the agent's error message", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse({ error: "No saved conversation 'c9'" })));
    await expect(getConversation("c9")).rejects.toThrow("No saved conversation 'c9'");
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("down", { status: 503 })));
    await expect(listConversations("s")).rejects.toThrow(/HTTP 503/);
  });
});
