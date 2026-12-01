import { describe, expect, it } from "vitest";
import { createSseParser } from "./sse";

function parseAll(chunks: string[]): string[] {
  const out: string[] = [];
  const parser = createSseParser((d) => out.push(d));
  chunks.forEach((c) => parser.push(c));
  parser.flush();
  return out;
}

describe("createSseParser", () => {
  it("parses complete events", () => {
    expect(parseAll(['data: {"a":1}\n\ndata: {"b":2}\n\n'])).toEqual(['{"a":1}', '{"b":2}']);
  });

  it("handles events split across chunks at any point", () => {
    const text = 'data: {"type":"schema"}\n\ndata: {"type":"summary"}\n\n';
    for (let cut = 1; cut < text.length; cut++) {
      expect(parseAll([text.slice(0, cut), text.slice(cut)])).toEqual(['{"type":"schema"}', '{"type":"summary"}']);
    }
  });

  it("handles CRLF, including a CR/LF pair split between chunks", () => {
    expect(parseAll(['data: {"x":1}\r', "\n\r\n"])).toEqual(['{"x":1}']);
  });

  it("joins multi-line data and ignores comments and other fields", () => {
    expect(parseAll([": keep-alive\n\nevent: msg\ndata: line1\ndata: line2\n\n"])).toEqual(["line1\nline2"]);
  });

  it("flushes a final event without a trailing blank line", () => {
    expect(parseAll(['data: {"last":true}'])).toEqual(['{"last":true}']);
  });
});
