import type { NextConfig } from "next";

// Backend the dev server forwards /api/* to, for devices on the same Wi-Fi
// (an ASHA worker's phone) that can't reach the laptop's localhost directly.
const BACKEND = process.env.BACKEND_INTERNAL_URL || "http://localhost:8000";

const nextConfig: NextConfig = {
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${BACKEND}/api/:path*` }];
  },
  // Let phones on the local network load the dev server's scripts.
  allowedDevOrigins: ["192.168.*.*", "10.*.*.*", "172.16.*.*", "*.local"],
};

export default nextConfig;
