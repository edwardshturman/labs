import { CanvasTexture, NearestFilter, NoColorSpace } from "three"

/** Drawn after the ramp, in the order the cell shader numbers edge directions. */
export const EDGE_GLYPHS = ["-", "/", "|", "\\"]

/**
 * One row of glyphs, each exactly one cell in device pixels, so the effect can
 * sample 1:1 with nearest filtering and stay crisp.
 */
export function createGlyphAtlas(ramp: string, cellW: number, cellH: number) {
  const glyphs = [...ramp, ...EDGE_GLYPHS]
  const canvas = document.createElement("canvas")
  canvas.width = glyphs.length * cellW
  canvas.height = cellH
  const ctx = canvas.getContext("2d")!
  ctx.fillStyle = "#000"
  ctx.fillRect(0, 0, canvas.width, canvas.height)
  ctx.fillStyle = "#fff"
  ctx.textAlign = "center"
  ctx.textBaseline = "middle"
  ctx.font = `600 ${cellH}px ui-monospace, "SF Mono", Menlo, Consolas, monospace`
  glyphs.forEach((glyph, i) => {
    ctx.save()
    ctx.beginPath()
    ctx.rect(i * cellW, 0, cellW, cellH)
    ctx.clip()
    ctx.fillText(glyph, (i + 0.5) * cellW, cellH * 0.54)
    ctx.restore()
  })
  const texture = new CanvasTexture(canvas)
  texture.minFilter = texture.magFilter = NearestFilter
  texture.generateMipmaps = false
  texture.flipY = false
  texture.colorSpace = NoColorSpace
  return { texture, rampLength: [...ramp].length, count: glyphs.length }
}
