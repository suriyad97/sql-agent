import { afterEach, describe, expect, it, vi } from "vitest";
import { askAgent, newSessionId, toEvent } from "./api";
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
