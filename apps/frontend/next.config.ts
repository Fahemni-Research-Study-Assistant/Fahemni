
import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  experimental: {
    proxyClientMaxBodySize: "110mb",
  },
  output: "standalone",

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
