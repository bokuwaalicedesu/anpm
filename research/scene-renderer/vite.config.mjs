import { defineConfig } from "vite";

// Only trusted renderer code goes through Vite. The generated module is served verbatim per job.
export default defineConfig({
  publicDir: false,
  build: {
    target: "es2022",
    lib: {
      entry: { engine: "browser/engine.mjs", viewer: "browser/viewer.mjs" },
      formats: ["es"],
      fileName: (_format, entry) => entry + ".mjs",
    },
  },
});
