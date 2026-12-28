import type { NextConfig } from "next";

// When BACKEND_URL is set (e.g. http://localhost:8000), the investigation, intake, decision and recovery endpoints are
// served by the FastAPI + PostgreSQL backend instead of the built-in Next.js route handlers.
const backend = process.env.BACKEND_URL?.replace(/\/$/, "");

const nextConfig: NextConfig = {
  reactStrictMode: true,
  async rewrites() {
    if (!backend) return [];
    const paths = ["investigate", "incidents", "decisions", "recovery", "stats", "evaluate", "platform", "audit/export", "orgs", "invitations", "monitoring", "setup"];
    const rules = [
      ...paths.map((p) => ({ source: `/api/${p}`, destination: `${backend}/api/${p}` })),
      { source: "/api/auth/:action", destination: `${backend}/api/auth/:action` }, // signup, login, logout, me
      // ":path+" and not ":path*": with nothing after the name, Vercel turns ":path*" into "/api/orgs/", which the backend answers with a
      // redirect to its own address, and the browser blocks that. The plain address is in the list above.
      ...["orgs", "invitations", "telemetry", "incidents", "monitoring"].map((p) => ({ source: `/api/${p}/:path+`, destination: `${backend}/api/${p}/:path+` })),
    ];
    return { beforeFiles: rules, afterFiles: [], fallback: [] };
  },
};

export default nextConfig;
