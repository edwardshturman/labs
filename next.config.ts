import { statSync } from "node:fs"
import type { NextConfig } from "next"
import { PHASE_DEVELOPMENT_SERVER } from "next/constants"

const config = (phase: string): NextConfig => ({
  cacheComponents: true,
  partialPrefetching: true,
  reactCompiler: true,
  devIndicators: { position: "bottom-right" }, // the joystick rests at the bottom left
  compiler: {
    define: {
      // false in production, so the tuning panel is dropped from the bundle
      __DEV_PANEL__: phase === PHASE_DEVELOPMENT_SERVER,
      // for the progress bar
      __LAB_BYTES__: statSync("public/models/lab.glb").size
    }
  }
})

export default config
