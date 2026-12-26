import { Color, DataUtils, MathUtils, type WebGLRenderer } from "three"
import type { AsciiEffect } from "./ascii/AsciiEffect"
import { EDGE_GLYPHS } from "./ascii/glyphs"
import type { AsciiParams } from "./ascii/params"

/** One frame of the lab as text. `config/still.json` holds one for desktop and one for touch screens. */
export interface Still {
  cols: number
  rows: number
  text: string
  /** Images, one square per character: the color of each glyph, and of the cell behind it. */
  ink: string
  fill: string
}

/** Development only. Turns the cells of the last frame into text, with the same math as the ASCII shader. */
export function captureStill(
  renderer: WebGLRenderer,
  ascii: AsciiEffect,
  params: AsciiParams
): Still {
  const { cols, rows, data } = ascii.readCells(renderer)
  const ramp = [...params.ramp]
  const background = new Color(params.background)
  const ink = new ImageData(cols, rows)
  const fill = new ImageData(cols, rows)
  const color = new Color()
  const lines: string[] = []
  for (let y = 0; y < rows; y++) {
    let line = ""
    for (let x = 0; x < cols; x++) {
      const i = (y * cols + x) * 4
      const [r, g, b, edge] = [0, 1, 2, 3].map((c) =>
        DataUtils.fromHalfFloat(data[i + c])
      )
      const grey = 0.2126 * r + 0.7152 * g + 0.0722 * b
      const level = MathUtils.clamp(
        (Math.max(grey, 0) ** 0.4545 - params.black) /
          Math.max(params.white - params.black, 0.001),
        0,
        1
      )
      const t =
        MathUtils.clamp((level - 0.5) * params.contrast + 0.5, 0, 1) **
        params.gamma

      color.set(params.foreground)
      if (params.colorMode === "sampled") {
        const [red, green, blue] = [r, g, b].map((v) =>
          Math.max(MathUtils.lerp(grey, v, params.saturation), 0)
        )
        const peak = Math.max(red, green, blue, 0.0001)
        const lift =
          params.glyphBrightness * MathUtils.smoothstep(peak, 0, 0.05)
        color
          .setRGB(red, green, blue)
          .multiplyScalar(MathUtils.lerp(peak, 1, lift) / peak)
      }
      const onEdge = edge > 0.5
      line += onEdge
        ? EDGE_GLYPHS[Math.round(edge) - 1]
        : ramp[Math.floor(t * (ramp.length - 1) + 0.5)]
      paint(
        fill,
        i,
        color
          .clone()
          .multiplyScalar(params.fill * t)
          .add(background)
      )
      paint(ink, i, color.multiplyScalar(onEdge ? params.edgeBoost : 1))
    }
    lines.push(line)
  }
  return {
    cols,
    rows,
    text: lines.join("\n"),
    ink: encode(ink),
    fill: encode(fill)
  }
}

function paint(image: ImageData, i: number, color: Color) {
  const { r, g, b } = color.clone().convertLinearToSRGB()
  image.data.set([r * 255, g * 255, b * 255, 255], i)
}

function encode(image: ImageData) {
  const cells = new OffscreenCanvas(image.width, image.height)
  cells.getContext("2d")!.putImageData(image, 0, 0)
  // WebP stores color at half resolution, so two pixels per cell keep neighbors apart
  const canvas = document.createElement("canvas")
  canvas.width = image.width * 2
  canvas.height = image.height * 2
  const context = canvas.getContext("2d")!
  context.imageSmoothingEnabled = false
  context.drawImage(cells, 0, 0, canvas.width, canvas.height)
  return canvas.toDataURL("image/webp", 0.9)
}
