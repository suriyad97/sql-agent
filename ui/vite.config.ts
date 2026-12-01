import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv } from "vite";

// In development the browser talks to Vite, and Vite forwards the agent's two
// endpoints to the Python agent (python -m app.agentcore_main, port 8080).
// That avoids CORS and keeps the same URLs as on AgentCore.
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, import.meta.dirname, "");
  const target = env.AGENT_PROXY_TARGET || "http://127.0.0.1:8080";
  const proxy = { "/invocations": target, "/ping": target };

  return {
    plugins: [react()],
    server: { port: 5173, proxy },
    preview: { port: 4173, proxy },
  };
});
