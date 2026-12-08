import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";

// The API base URL is baked in at build time as the __API_BASE__ constant
// (instead of reading import.meta.env inside components) so that Jest,
// which can't parse import.meta, can supply its own value in jest.config.cjs.
//
//   local dev:  defaults to http://localhost:8000 (uvicorn)
//   deployed:   VITE_API_URL=https://xxxx.execute-api.<region>.amazonaws.com npm run build
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "");
  return {
    plugins: [react()],
    define: {
      __API_BASE__: JSON.stringify(env.VITE_API_URL || "http://localhost:8000"),
    },
    server: { port: 5173 },
  };
});
