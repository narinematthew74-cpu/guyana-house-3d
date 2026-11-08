import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  distDir: process.env.NODE_ENV==='development'&&process.env.GHAI_RESEARCH_COMPARISON==='1'?'.next-research':'.next',
  typescript: {tsconfigPath:process.env.NODE_ENV==='development'&&process.env.GHAI_RESEARCH_COMPARISON==='1'?'tsconfig.research.json':'tsconfig.json'},
  output: "standalone",
  // Generated native resources must never be traced back into their own service bundle.
  outputFileTracingExcludes: { '/*': ['./src-tauri/**/*', './desktop-shell/**/*'] },
  allowedDevOrigins: ["127.0.0.1"],
  experimental: { proxyClientMaxBodySize: '50mb' },
};

export default nextConfig;
