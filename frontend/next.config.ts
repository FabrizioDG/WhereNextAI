import type { NextConfig } from "next";

const backendUrl = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  // Next 16 tries to write its own AGENTS.md into this repo; keep ours untouched.
  agentRules: false,
  experimental: {
    agentUpgrade: false,
    // The /api rewrite proxy gives up after 30 s by default, while a cold live search
    // (destination research for every candidate, at concurrency 4) can run for minutes:
    // the browser got a 500 although the backend finished and saved the run, locally and
    // on Render. Render allows far longer responses, so wait instead of failing.
    proxyTimeout: 300_000,
  },
  allowedDevOrigins: ["127.0.0.1", "localhost"],
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${backendUrl}/api/:path*` }];
  },
};

export default nextConfig;
