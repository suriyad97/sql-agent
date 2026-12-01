/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Base URL of the agent. Leave empty in development (Vite proxies to the local agent). */
  readonly VITE_AGENT_URL?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
