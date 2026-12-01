/**
 * Minimal Server-Sent Events parser for fetch() streams.
 * (EventSource can't send a POST body, so the stream is read by hand.)
 *
 * Feed it text chunks as they arrive; it calls onMessage with the data of
 * each complete event. Chunks may split anywhere, even inside "\r\n".
 */
export function createSseParser(onMessage: (data: string) => void) {
  let buffer = "";

  const dispatch = (block: string) => {
    const data = block
      .split("\n")
      .filter((line) => line.startsWith("data:"))
      .map((line) => line.slice(5).replace(/^ /, ""))
      .join("\n");
    if (data) onMessage(data);
  };

  return {
    push(chunk: string) {
      // Normalise line endings; a "\r" at the very end may be half of "\r\n", so keep it.
      buffer = (buffer + chunk).replace(/\r\n/g, "\n").replace(/\r(?!$)/g, "\n");
      let boundary = buffer.indexOf("\n\n");
      while (boundary !== -1) {
        dispatch(buffer.slice(0, boundary));
        buffer = buffer.slice(boundary + 2);
        boundary = buffer.indexOf("\n\n");
      }
    },
    flush() {
      const rest = buffer.replace(/\r$/, "");
      buffer = "";
      if (rest.trim()) dispatch(rest);
    },
  };
}
