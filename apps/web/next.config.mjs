/** @type {import('next').NextConfig} */
const nextConfig = {
  // Use standalone output in container builds (Docker), default on local host to avoid Windows symlink restrictions
  output: process.env.BUILD_STANDALONE === "true" ? "standalone" : undefined,
  reactStrictMode: true,
  poweredByHeader: false,
  eslint: {
    ignoreDuringBuilds: false,
  },
  typescript: {
    ignoreBuildErrors: false,
  },
};

export default nextConfig;
