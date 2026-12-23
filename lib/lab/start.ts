import { ClearPass, EffectComposer, EffectPass } from "postprocessing"
import {
  AmbientLight,
  DirectionalLight,
  HalfFloatType,
  PerspectiveCamera,
  Scene,
  WebGLRenderer
} from "three"
import { AsciiEffect } from "./ascii/AsciiEffect"
import { defaultParams } from "./ascii/params"
import { ScenePass } from "./ascii/ScenePass"
import { loadCollider } from "./loadCollider"
import { loadLab } from "./loadLab"
import { createVisitor } from "./visitor"

const MAX_PIXEL_RATIO = 1.5

/** Runs the lab on a canvas. `enter` locks the pointer for walking and must be called from a click. */
export async function startLab(
  canvas: HTMLCanvasElement,
  onProgress: (fraction: number) => void,
  signal: AbortSignal
) {
  const params = defaultParams()
  const mobile = matchMedia("(pointer: coarse)")

  const [lab, collider] = await Promise.all([
    loadLab("/models/lab.glb", onProgress),
    loadCollider("/models/lab-collision.glb")
  ])
  if (signal.aborted) {
    lab.dispose()
    return { enter() {}, stop() {} }
  }

  const renderer = new WebGLRenderer({
    canvas,
    antialias: false,
    depth: false,
    stencil: false,
    powerPreference: "high-performance"
  })
  const pixelRatio = () => Math.min(devicePixelRatio, MAX_PIXEL_RATIO)
  const scene = new Scene()
  scene.add(lab.root, new AmbientLight(0xffffff, 1.6))
  const sun = new DirectionalLight(0xffffff, 2.2)
  sun.position.set(1.5, 4, -3)
  scene.add(sun)

  const camera = new PerspectiveCamera(68, 1, 0.05, 40)
  const visitor = createVisitor(camera, canvas, collider)

  const composer = new EffectComposer(renderer, {
    frameBufferType: HalfFloatType
  })
  const scenePass = new ScenePass(scene, camera)
  const ascii = new AsciiEffect(scenePass.target, camera, pixelRatio)
  // ClearPass leaves the full-resolution buffer empty; unfiltered objects will be drawn into it later.
  composer.addPass(new ClearPass())
  composer.addPass(scenePass)
  composer.addPass(new EffectPass(camera, ascii))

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

  let last = 0
  renderer.setAnimationLoop((now) => {
    if (document.hidden) return
    const delta = (now - last) / 1000
    last = now
    visitor.update(now / 1000, delta)
    lab.fadeHallway(visitor.at)
    composer.render(delta)
  })

  let closePanel: (() => void) | undefined
  if (__DEV_PANEL__) {
    const { openDebugPanel } = await import("./debugPanel")
    if (!signal.aborted)
      closePanel = openDebugPanel(params, applyParams, {
        visitor,
        setFilter(on) {
          scenePass.setSharp(!on)
          ascii.bypass = !on
        }
      })
  }

  return {
    enter: visitor.enter,
    stop() {
      closePanel?.()
      renderer.setAnimationLoop(null)
      observer.disconnect()
      visitor.dispose()
      composer.dispose()
      lab.dispose()
      renderer.dispose()
    }
  }
}
