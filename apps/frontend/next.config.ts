
import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  output: "standalone",
  experimental: { proxyClientMaxBodySize: "26mb" },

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
