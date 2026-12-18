import react from "@vitejs/plugin-react";
import { resolve } from "node:path";
import { defineConfig } from "vitest/config";

const api = process.env.PLINTH_API_URL ?? "http://localhost:8000";

export default defineConfig({
  plugins: [react()],
  server: { port: 5173, proxy: { "/api": { target: api, changeOrigin: true } } },
  preview: { port: 4173, proxy: { "/api": { target: api, changeOrigin: true } } },
  build: {
    target: "es2022",
    sourcemap: true,
    chunkSizeWarningLimit: 1600,
    rollupOptions: {
      // demo.html is a standalone viewer that opens a built model without the API
      input: { main: resolve(__dirname, "index.html"), demo: resolve(__dirname, "demo.html") },
      output: {
        // Vite 8 bundles with Rolldown: group the 3D stack into one cacheable vendor chunk.
        advancedChunks: {
          groups: [
            // the walk view's ambient occlusion, bloom and anti-aliasing, cached on their own
            {
              name: "effects",
              test: /node_modules[\\/](postprocessing|n8ao|@react-three[\\/]postprocessing)[\\/]/,
              priority: 1,
            },
            {
              name: "three",
              test: /node_modules[\\/](three|@react-three[\\/](?!postprocessing)[^\\/]+|three-stdlib|camera-controls)[\\/]/,
              priority: 2,
            },
          ],
        },
      },
    },
  },
  // the model-based tests parse and walk a full built house, which can take a while on CI
  test: { environment: "node", include: ["src/**/*.test.ts"], testTimeout: 30_000 },
});
