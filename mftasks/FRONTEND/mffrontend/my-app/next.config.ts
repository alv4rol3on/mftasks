import type { NextConfig } from "next";

const backendInternalUrl =
  process.env.BACKEND_INTERNAL_URL || "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  allowedDevOrigins: ["192.168.202.10"],
  skipTrailingSlashRedirect: true,
  devIndicators: false,
  poweredByHeader: false,
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "X-Frame-Options", value: "DENY" },
          { key: "Referrer-Policy", value: "same-origin" },
          {
            key: "Permissions-Policy",
            value: "camera=(), microphone=(), geolocation=()",
          },
        ],
      },
    ];
  },
  experimental: {
    // El upload pasa por el proxy de Next; permite hasta 50 MB configurados
    // en admin más el overhead multipart.
    proxyClientMaxBodySize: "60mb",
  },
  async rewrites() {
    return [
      {
        source: "/api/:path*/",
        destination: `${backendInternalUrl}/api/:path*/`,
      },
      {
        source: "/ws/:path*/",
        destination: `${backendInternalUrl}/ws/:path*/`,
      },
      {
        // Adjuntos: /media/tareas/<archivo> (sin slash final) -> backend.
        source: "/media/:path*",
        destination: `${backendInternalUrl}/media/:path*`,
      },
    ];
  },
};

export default nextConfig;
