import type { NextConfig } from "next";
import { initOpenNextCloudflareForDev } from "@opennextjs/cloudflare";

// cacheComponents / partialPrefetching are left off for now: the Cloudflare (OpenNext) runtime
// hung on prerendered PPR responses in local preview. Revisit when Cloudflare's adapter is verified.
const nextConfig: NextConfig = {
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;

initOpenNextCloudflareForDev();
