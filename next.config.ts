import type { NextConfig } from "next";

// When BACKEND_URL is set (e.g. http://localhost:8000), the investigation, intake, decision and recovery endpoints are
// served by the FastAPI + PostgreSQL backend instead of the built-in Next.js route handlers. /api/evaluate stays in Next.js until it is ported.
const backend = process.env.BACKEND_URL?.replace(/\/$/, "");

const nextConfig: NextConfig = {
  reactStrictMode: true,
  async rewrites() {
    if (!backend) return [];
    const paths = ["investigate", "incidents", "decisions", "recovery", "stats"];
    return { beforeFiles: paths.map((p) => ({ source: `/api/${p}`, destination: `${backend}/api/${p}` })), afterFiles: [], fallback: [] };
  },
};

export default nextConfig;
