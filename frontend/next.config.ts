import type { NextConfig } from "next";

const backend = process.env.BIZSIM_API_ORIGIN ?? "http://127.0.0.1:8000";

const config: NextConfig = {
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${backend}/:path*` }];
  },
  devIndicators: false,
};

export default config;
