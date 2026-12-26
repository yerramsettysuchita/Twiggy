import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  /* config options here */
  // A second build folder (NEXT_DIST_DIR=.next-ui) lets a check run beside a server already using .next
  distDir: process.env.NEXT_DIST_DIR || ".next",
  cacheComponents: true,
  poweredByHeader: false,
  devIndicators: false, // keeps dev screenshots (hero poster, reviews) free of the Next badge
  // Security headers on every page (NFR): no MIME sniffing, never framed, no full URLs leaked to other sites.
  // The microphone stays allowed for this site only (Hinglish voice input); camera and location are off.
  async headers() {
    return [{
      source: "/:path*",
      headers: [
        { key: "X-Content-Type-Options", value: "nosniff" },
        { key: "X-Frame-Options", value: "DENY" },
        { key: "Content-Security-Policy", value: "frame-ancestors 'none'" },
        { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
        { key: "Permissions-Policy", value: "camera=(), geolocation=(self), microphone=(self)" },
      ],
    }]
  },
  partialPrefetching: true,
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
