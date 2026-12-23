import { Pass } from "postprocessing"
import {
  DepthTexture,
  HalfFloatType,
  LinearFilter,
  NearestFilter,
  UnsignedIntType,
  Vector2,
  WebGLRenderTarget,
  type PerspectiveCamera,
  type Scene,
  type WebGLRenderer
} from "three"

/**
 * Renders the scene into its own reduced-resolution target. The ASCII effect only
 * needs a few samples per character cell, and the composer's full-resolution buffer
 * stays free for objects that will later be drawn unfiltered.
 */
export class ScenePass extends Pass {
  readonly target: WebGLRenderTarget
  private readonly labScene: Scene
  private readonly labCamera: PerspectiveCamera

  private readonly fullSize = new Vector2(1, 1)
  private resolutionScale = 0.5

  constructor(scene: Scene, camera: PerspectiveCamera) {
    super("ScenePass")
    this.labScene = scene
    this.labCamera = camera
    this.needsSwap = false
    const depthTexture = new DepthTexture(1, 1, UnsignedIntType)
    depthTexture.minFilter = depthTexture.magFilter = NearestFilter
    this.target = new WebGLRenderTarget(1, 1, {
      type: HalfFloatType,
      minFilter: LinearFilter,
      magFilter: LinearFilter,
      depthTexture
    })
  }

  override render(renderer: WebGLRenderer) {
    renderer.setRenderTarget(this.target)
    renderer.clear()
    renderer.render(this.labScene, this.labCamera)
  }

  /** Full resolution with antialiasing, for looking at the scene without the ASCII filter. */
  setSharp(sharp: boolean) {
    this.resolutionScale = sharp ? 1 : 0.5
    this.target.samples = sharp ? 4 : 0
    this.target.dispose()
    this.setSize(this.fullSize.x, this.fullSize.y)
  }

  override setSize(width: number, height: number) {
    this.fullSize.set(width, height)
    this.target.setSize(
      Math.max(1, Math.round(width * this.resolutionScale)),
      Math.max(1, Math.round(height * this.resolutionScale))
    )
  }

  override dispose() {
    this.target.depthTexture?.dispose()
    this.target.dispose()
    super.dispose()
  }
}
