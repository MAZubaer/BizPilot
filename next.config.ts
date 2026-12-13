import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Tailwind CSS v4 via Turbopack (from the create-next-app template).
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },

  // Local dev only: forward /api/* to FastAPI (uvicorn on port 8000), so the
  // browser code can always call relative URLs like "/api/health".
  // On Vercel, vercel.json sends /api/* to the Python service before Next.js.
  async rewrites() {
    if (process.env.NODE_ENV !== "development") return [];
    return [
      { source: "/api/:path*", destination: "http://127.0.0.1:8000/api/:path*" },
    ];
  },
};

export default nextConfig;
