import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { VitePWA } from "vite-plugin-pwa";
import { colors } from "./src/designTokens";

export default defineConfig({
  plugins: [
    react(),
    VitePWA({
      // Reload onto a new build right away; the reading position lives in the
      // backend, so the reload loses nothing.
      registerType: "autoUpdate",
      injectRegister: null,
      devOptions: { enabled: false },
      manifest: {
        name: "Spoilerfreier Lesebegleiter",
        short_name: "Lesebegleiter",
        description: "Ein spoilerfreier Lesebegleiter für deine EPUB-Bücher.",
        id: "/",
        start_url: "/",
        scope: "/",
        display: "standalone",
        background_color: colors.light.background,
        theme_color: colors.light.surface,
        icons: [
          {
            src: "/icons/reader-192.png",
            sizes: "192x192",
            type: "image/png",
            purpose: "any",
          },
          {
            src: "/icons/reader-512.png",
            sizes: "512x512",
            type: "image/png",
            purpose: "any",
          },
          {
            src: "/icons/reader.svg",
            sizes: "any",
            type: "image/svg+xml",
            purpose: "any maskable",
          },
        ],
      },
      workbox: {
        globPatterns: ["**/*.{css,html,js,svg}"],
        // Load the page from the server and use the cached shell only offline:
        // a cached page of an older build may reject the responses of a newer
        // backend. Without these two, the precache would answer first.
        directoryIndex: null,
        navigateFallback: null,
        runtimeCaching: [
          {
            urlPattern: ({ request, url }) =>
              request.mode === "navigate" && !/^\/api(?:\/|$)/.test(url.pathname),
            handler: "NetworkOnly",
            options: { precacheFallback: { fallbackURL: "/index.html" } },
          },
        ],
      },
    }),
  ],
  server: {
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api/, ""),
      },
    },
  },
  test: {
    environment: "jsdom",
    setupFiles: "./src/test-setup.ts",
    // Some whole-app tests take longer than the default 5s on slower
    // machines, and a single findBy may wait that long (see the setup file).
    testTimeout: 30000,
    // Vitest empties CSS by default; style tests need the real stylesheet.
    css: { include: [/style\.css/] },
  },
});
