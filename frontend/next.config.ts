import path from "node:path";
import { loadEnvConfig } from "@next/env";
import type { NextConfig } from "next";

// The app reads the repo's root .env (next always runs from frontend/). Next has already loaded
// frontend/ by now and @next/env caches that result, so force a reload for the root folder.
loadEnvConfig(path.resolve(process.cwd(), ".."), process.env.NODE_ENV !== "production", console, true);

// The SQL driver has a native addon (lz4) that the bundler cannot place; load it from node_modules.
const nextConfig: NextConfig = { serverExternalPackages: ["@databricks/sql"] };

export default nextConfig;
