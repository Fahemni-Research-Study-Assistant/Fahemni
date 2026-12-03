
import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  output: "standalone",
  experimental: {
    proxyClientMaxBodySize: "26mb",
    // Local model answers can take minutes; the default limit is 30 seconds.
    // Slightly above the API's own OLLAMA_TIMEOUT (600 s), so its error arrives first.
    proxyTimeout: 630_000,
  },

  async rewrites() {
    return [
      {
        source: "/backend/:path*",
        destination:
          `${process.env.API_INTERNAL_URL ?? "http://localhost:8000"}/:path*`,
      },
    ];
  },
};

export default nextConfig;
