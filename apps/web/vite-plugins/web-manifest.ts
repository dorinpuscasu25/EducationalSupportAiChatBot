import type { Plugin } from "vite";

// The web app manifest that makes the app installable (desktop, Android, and
// iPhone via "Add to Home Screen"). It carries the build's app name, so it is
// generated here rather than kept in public/.
export function webManifest(appName: string): Plugin {
  const manifest = JSON.stringify(
    {
      // Preserve the identity previously inferred from start_url.
      id: "/sessions",
      name: appName,
      short_name: appName,
      description: "Asistentul academiei pentru cursanți și echipă.",
      lang: "ro",
      start_url: "/sessions",
      scope: "/",
      display: "standalone",
      background_color: "#080808",
      theme_color: "#080808",
      icons: [
        { src: "/icons/icon-192.png", sizes: "192x192", type: "image/png" },
        { src: "/icons/icon-512.png", sizes: "512x512", type: "image/png" },
        {
          src: "/icons/icon-512.png",
          sizes: "512x512",
          type: "image/png",
          purpose: "maskable",
        },
      ],
    },
    null,
    2,
  );
  return {
    name: "web-manifest",
    configureServer(server) {
      server.middlewares.use("/manifest.webmanifest", (_req, res) => {
        res.setHeader("Content-Type", "application/manifest+json");
        res.end(manifest);
      });
    },
    generateBundle() {
      this.emitFile({
        type: "asset",
        fileName: "manifest.webmanifest",
        source: manifest,
      });
    },
  };
}
