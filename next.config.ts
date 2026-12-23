import type { NextConfig } from "next"
import { PHASE_DEVELOPMENT_SERVER } from "next/constants"

const config = (phase: string): NextConfig => ({
  cacheComponents: true,
  partialPrefetching: true,
  reactCompiler: true,
  compiler: {
    // false in production, so the tuning panel is dropped from the bundle
    define: { __DEV_PANEL__: phase === PHASE_DEVELOPMENT_SERVER }
  }
})

export default config
