/** @type {import('next').NextConfig} */
const apiOrigin = process.env.API_ORIGIN; // only for running `next dev` without the reverse proxy

const nextConfig = {
  output: "standalone",
  poweredByHeader: false,
  async rewrites() {
    if (!apiOrigin) return [];
    return [
      { source: "/api/:path*", destination: `${apiOrigin}/api/:path*` },
      { source: "/u/:path*", destination: `${apiOrigin}/u/:path*` },
    ];
  },
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "Referrer-Policy", value: "same-origin" },
          { key: "X-Frame-Options", value: "DENY" },
        ],
      },
    ];
  },
};

export default nextConfig;
