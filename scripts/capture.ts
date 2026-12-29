// Render the app's actual spawn camera and use the same exporter as the dev panel.
// Route every request locally so this works offline, without a Next server.
import { execFileSync } from "node:child_process"
import { readFileSync } from "node:fs"
import { type Browser, chromium } from "playwright-core"

const launch = () => chromium.launch({ channel: "chrome" })

if (import.meta.main && process.argv[2] === "--check") {
  const browser = await launch()
  await browser.close()
}

export async function capture(models: Record<string, Buffer>) {
  const browser = await launch()
  try {
    return await render(browser, models)
  } finally {
    await browser.close()
  }
}

async function render(browser: Browser, models: Record<string, Buffer>) {
  const bundle = execFileSync(
    "bun",
    [
      "build",
      "lib/lab/start.ts",
      "--target=browser",
      "--define=__DEV_PANEL__=true",
      `--define=__LAB_BYTES__=${models["public/models/lab.glb"].length}`
    ],
    { maxBuffer: 16 * 1024 * 1024 }
  )
  const page = await browser.newPage({
    viewport: { width: 1200, height: 630 },
    deviceScaleFactor: 1,
    reducedMotion: "reduce"
  })
  await page.route("**/*", (route) => {
    const path = new URL(route.request().url()).pathname
    if (path === "/")
      return route.fulfill({
        contentType: "text/html",
        body: "<style>body{margin:0}canvas{width:100vw;height:100vh;display:block}</style><canvas></canvas>"
      })
    if (path === "/start.js")
      return route.fulfill({ contentType: "text/javascript", body: bundle })
    const model = models["public" + path]
    if (model)
      return route.fulfill({ body: model, contentType: "model/gltf-binary" })
    return route.abort()
  })
  await page.goto("http://localhost/")
  await page.evaluate(async (url) => {
    const { startLab }: typeof import("../lib/lab/start") = await import(url)
    const canvas = document.querySelector("canvas")
    if (!canvas) throw new Error("Missing preview canvas")
    const noop = () => {}
    await startLab(canvas, {
      signal: new AbortController().signal,
      stick: document.createElement("div"),
      stillExport: true,
      onWalk: noop,
      onProgress: noop,
      onInterrupt: noop
    })
  }, "/start.js")
  const download = page.waitForEvent("download")
  await page.getByText("export still.json", { exact: true }).click()
  await page.addStyleTag({
    content: "body > :not(canvas){display:none!important}"
  })
  return {
    "config/still.json": readFileSync(await (await download).path()),
    "app/opengraph-image.png": await page.screenshot()
  }
}
