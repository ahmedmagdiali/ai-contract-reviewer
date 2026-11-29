import type { NextConfig } from "next";

// In development the API runs separately; requests to /api are proxied to it so the browser
// sees a single origin (required for the SameSite session cookie). In production the reverse
// proxy (Caddy) routes /api to the backend before requests reach Next.js.
const backendUrl = process.env.BACKEND_INTERNAL_URL ?? "http://localhost:8000";

const nextConfig: NextConfig = {
  output: "standalone",
  poweredByHeader: false,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${backendUrl}/api/:path*` }];
  },
};

export default nextConfig;
