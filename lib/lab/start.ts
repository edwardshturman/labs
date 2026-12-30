import { EffectComposer, EffectPass } from "postprocessing"
import {
  AmbientLight,
  DirectionalLight,
  HalfFloatType,
  MathUtils,
  PerspectiveCamera,
  Scene,
  WebGLRenderer
} from "three"
import cameraConfig from "@/config/camera.json"
import layout from "@/config/layout.json"
import { AsciiEffect } from "./ascii/AsciiEffect"
import { defaultParams } from "./ascii/params"
import { ScenePass } from "./ascii/ScenePass"
import { loadCollider } from "./loadCollider"
import { loadExtras, loadLab } from "./loadLab"
import { createObjectInteractions } from "./objectInteractions"
import {
  AT_PRINTER,
  createPrinterScreen,
  type SignedInVisitor
} from "./printerScreen"
import { createVisitor, type Walking } from "./visitor"

const MAX_PIXEL_RATIO = 1.5

interface Options {
  signal: AbortSignal
  /** The on-screen joystick. */
  stick: HTMLElement
  /** Omitted by the offline frame exporter. */
  tooltip?: HTMLElement
  onSignIn?(): void
  /** Shown on the printer's screen. Signed-in visitors also get the extras. */
  signedIn?: SignedInVisitor
  /** Start at the printer. If its screen is on, watch it turn on. */
  fromSignIn?: boolean
  /** The offline exporter also takes a screenshot for the share image. */
  stillExport?: boolean
  onProgress(fraction: number): void
  onWalk(walking: Walking): void
  /** The browser can take the GPU away from a running page, and give it back later. */
  onInterrupt(interrupted: boolean): void
}

/**
 * Runs the lab on a canvas. Resolves once the first frame is drawn; rejects if WebGL2 or the model is unavailable.
 * `enter` starts walking and must be called from a click, as it may lock the pointer.
 */
export async function startLab(
  canvas: HTMLCanvasElement,
  {
    signal,
    stick,
    tooltip,
    onSignIn,
    signedIn,
    fromSignIn = false,
    stillExport,
    onProgress,
    onWalk,
    onInterrupt
  }: Options
) {
  signal.throwIfAborted()
  const params = defaultParams()
  if (stillExport) params.objectGlow = 0
  const mobile = matchMedia("(pointer: coarse)")

  // throws without WebGL2, before anything large is downloaded
  const renderer = new WebGLRenderer({
    canvas,
    antialias: false,
    depth: false,
    stencil: false,
    powerPreference: "high-performance"
  })
  renderer.setClearAlpha(0) // empty pixels are outside the glow mask
  const playlistUrl = stillExport
    ? undefined
    : process.env.NEXT_PUBLIC_SPOTIFY_PLAYLIST_URL?.trim()
  const extras = signedIn
    ? loadExtras("/api/extras", signal)
    : Promise.resolve(null)
  const [lab, collider] = await Promise.all([
    loadLab(
      "/models/lab.glb",
      onProgress,
      {
        spotify: playlistUrl
          ? () => window.open(playlistUrl, "_blank", "noopener,noreferrer")
          : undefined,
        signIn: onSignIn
      },
      extras
    ),
    loadCollider("/models/lab-collision.glb", extras)
  ]).catch((error) => {
    renderer.dispose()
    throw error
  })
  if (signal.aborted) {
    lab.dispose()
    renderer.dispose()
    signal.throwIfAborted()
  }

  const pixelRatio = () => Math.min(devicePixelRatio, MAX_PIXEL_RATIO)
  const scene = new Scene()
  scene.add(lab.root, new AmbientLight(0xffffff, 1.6))
  const sun = new DirectionalLight(0xffffff, 2.2)
  sun.position.set(1.5, 4, -3)
  scene.add(sun)

  const camera = new PerspectiveCamera(68, 1, 0.05, 40)
  const objects =
    tooltip && createObjectInteractions(lab, camera, canvas, tooltip, signal)
  const visitor = createVisitor(camera, collider, {
    canvas,
    stick,
    onWalk,
    onObjectClick: objects?.activate,
    start: fromSignIn ? AT_PRINTER : undefined
  })

  const composer = new EffectComposer(renderer, {
    frameBufferType: HalfFloatType
  })
  const scenePass = new ScenePass(scene, camera)
  const ascii = new AsciiEffect(scenePass.target, camera, pixelRatio)
  composer.addPass(scenePass)
  composer.addPass(new EffectPass(camera, ascii))

  const printer = lab.interactiveObjects.get("printer")
  const screen =
    printer && createPrinterScreen(printer, signedIn, { turnOn: fromSignIn })
  if (screen) scene.add(screen.mesh)

  const applyParams = () => {
    lab.setUnlit(params.unlit)
    ascii.apply(params, mobile.matches)
  }
  const resize = () => {
    const { clientWidth: w, clientHeight: h } = canvas
    if (!w || !h) return
    renderer.setPixelRatio(pixelRatio())
    camera.aspect = w / h
    camera.updateProjectionMatrix()
    composer.setSize(w, h, false)
    applyParams()
  }
  const observer = new ResizeObserver(resize)
  observer.observe(canvas)
  resize()

  const draw = (delta: number) => {
    visitor.update(delta)
    lab.fadeHallway(visitor.at)
    screen?.update(delta)
    composer.render(delta)
    objects?.update(visitor.walking)
  }
  draw(0)
  let last = performance.now()
  renderer.setAnimationLoop((now) => {
    if (document.hidden) return
    draw(Math.max(0, now - last) / 1000)
    last = now
  })

  // three.js has its own listeners for these, added first, which rebuild its state
  canvas.addEventListener(
    "webglcontextlost",
    () => {
      visitor.leave()
      onInterrupt(true)
    },
    { signal }
  )
  canvas.addEventListener(
    "webglcontextrestored",
    () => {
      draw(0)
      onInterrupt(false)
    },
    { signal }
  )

  let closePanel: (() => void) | undefined
  if (__DEV_PANEL__) {
    const [{ openDebugPanel }, { captureStill }] = await Promise.all([
      import("./debugPanel"),
      import("./captureStill")
    ])
    if (!signal.aborted)
      closePanel = openDebugPanel(params, applyParams, {
        visitor,
        setFilter(on) {
          scenePass.setSharp(!on)
          ascii.bypass = !on
        },
        captureStill(cols, rows) {
          const cell = ascii.cell
          renderer.setPixelRatio(1)
          camera.aspect = (cols * cell.x) / (rows * cell.y)
          camera.updateProjectionMatrix()
          composer.setSize(cols * cell.x, rows * cell.y, false)
          camera.position.set(
            layout.spawn.x,
            cameraConfig.eyeHeight,
            layout.spawn.z
          )
          camera.rotation.set(
            MathUtils.degToRad(cameraConfig.pitchDeg),
            MathUtils.degToRad(layout.spawn.yawDeg),
            0
          )
          lab.fadeHallway(layout.spawn)
          try {
            composer.render(0)
            // The exported cells include every object, before the final glow pass.
            return captureStill(renderer, ascii, params)
          } finally {
            resize()
          }
        }
      })
  }

  return {
    enter: visitor.enter,
    leave: visitor.leave,
    stop() {
      closePanel?.()
      renderer.setAnimationLoop(null)
      observer.disconnect()
      visitor.dispose()
      composer.dispose()
      screen?.dispose()
      lab.dispose()
      renderer.dispose()
    }
  }
}
