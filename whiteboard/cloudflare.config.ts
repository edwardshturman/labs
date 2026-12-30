import { bindings, defineConfig, exports } from "cf/config"
import * as entrypoint from "./src/index.ts" with { type: "cf-worker" }

export default defineConfig({
  worker: {
    name: "labs-whiteboard",
    compatibilityDate: "2026-12-17",
    entrypoint,
    observability: { enabled: true },
    env: {
      WHITEBOARD: bindings.durableObject({
        worker: "labs-whiteboard",
        exportName: "Whiteboard"
      }),
      WHITEBOARD_SECRET: bindings.secret(),
      // how often one address can connect. Generous, as everyone on campus may share one
      CONNECTIONS: bindings.rateLimit({
        namespace: "7301",
        simple: { limit: 120, period: 60 }
      })
    },
    exports: {
      Whiteboard: exports.durableObject({ storage: "sqlite" })
    }
  }
})
