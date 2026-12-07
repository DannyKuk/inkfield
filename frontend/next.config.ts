import type { NextConfig } from "next";

// Showcase mode: only the *.showcase.tsx routes, exported as static files with relative asset paths.
const showcase = process.env.SHOWCASE === "1";

const nextConfig: NextConfig = showcase
  ? {
      output: "export",
      distDir: "out/showcase",
      pageExtensions: ["showcase.tsx"],
      assetPrefix: "./",
      images: { unoptimized: true },
    }
  : {};

export default nextConfig;
