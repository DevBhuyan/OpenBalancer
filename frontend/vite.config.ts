import { defineConfig } from "vite";
import tailwindcss from "@tailwindcss/vite";
export default defineConfig({
  base: "/static/console/",
  plugins: [tailwindcss()],
  build: {
    license: { fileName: "licenses.txt" },
    outDir: "../openbalancer/static/console",
    emptyOutDir: true,
  },
});
