import path from "node:path";
import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  reactCompiler: true,
  experimental: {
    agentUpgrade: "security",
  },
  output: process.env.BUILD_TARGET === "desktop" ? "export" : "standalone",
  images: {
    unoptimized: true,
  },
  // Playwright's local browser uses the loopback origin for Next assets.
  allowedDevOrigins: ["127.0.0.1"],
  async rewrites() {
    if (process.env.PLAYWRIGHT_E2E !== "1") {
      return [];
    }
    return [
      {
        source: "/api/v1/:path*",
        // The isolated Playwright server must never proxy into a developer's
        // running API. Route E2E API traffic to a closed local test sink.
        destination: "http://127.0.0.1:9/api/v1/:path*",
      },
    ];
  },
  // Explicitly opt in to the Next 16 default bundler while retaining the
  // webpack fallback used by the desktop build and CI compatibility checks.
  turbopack: {
    root: path.resolve(__dirname),
  },
  webpack: (config) => {
    config.resolve ??= {};
    config.resolve.alias = {
      ...(config.resolve.alias ?? {}),
      canvas: false,
    };
    return config;
  },
};

export default nextConfig;
