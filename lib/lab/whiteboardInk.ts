import {
  CanvasTexture,
  CustomBlending,
  LinearMipmapLinearFilter,
  Mesh,
  MeshBasicMaterial,
  OneFactor,
  OneMinusSrcAlphaFactor,
  PlaneGeometry,
  SRGBColorSpace,
  ZeroFactor
} from "three"
import type { Board } from "@/lib/whiteboard/board"
import { paint } from "@/lib/whiteboard/paint"
import { MARKER } from "@/lib/whiteboard/protocol"
import type { Glass } from "./whiteboardGlass"

const TEXTURE = { width: 1536, height: 1024 }
const GAP = 0.002 // metres in front of the glass
export const THICKNESS = 1.7 * MARKER // or it's hard to make out from across the room

/** What's drawn on the whiteboard, over its glass. */
export function createWhiteboardInk(glass: Glass, board: Board) {
  const canvas = document.createElement("canvas")
  canvas.width = TEXTURE.width
  canvas.height = TEXTURE.height
  const context = canvas.getContext("2d")!
  const texture = new CanvasTexture(canvas)
  texture.colorSpace = SRGBColorSpace
  texture.minFilter = LinearMipmapLinearFilter
  texture.anisotropy = 8
  texture.premultiplyAlpha = true // or the clear parts darken the edges of strokes

  const material = new MeshBasicMaterial({
    map: texture,
    transparent: true,
    blending: CustomBlending,
    blendSrc: OneFactor,
    blendDst: OneMinusSrcAlphaFactor,
    // leaves the scene's alpha alone: it marks what glows
    blendSrcAlpha: ZeroFactor,
    blendDstAlpha: OneFactor
  })

  const { width, height } = glass
  const plane = new PlaneGeometry(width, height)
  const mesh = new Mesh(plane, material)
  mesh.position.set(width / 2, height / 2, GAP)
  glass.group.add(mesh)

  let painted = -1
  return {
    update() {
      if (painted === board.version) return
      painted = board.version
      paint(context, board.strokes(), THICKNESS)
      texture.needsUpdate = true
    },
    dispose() {
      texture.dispose()
      material.dispose()
      plane.dispose()
    }
  }
}
