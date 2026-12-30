import type { Stroke } from "./board"
import { COLORS, HEIGHT, MARKER, WIDTH } from "./protocol"

/** Draws the strokes over whatever size the canvas is, and nothing behind them. */
export function paint(
  c: CanvasRenderingContext2D,
  strokes: readonly Stroke[],
  thickness = MARKER
) {
  const { width, height } = c.canvas
  c.setTransform(1, 0, 0, 1, 0, 0)
  c.clearRect(0, 0, width, height)
  c.scale(width / WIDTH, height / HEIGHT)
  c.lineCap = c.lineJoin = "round"
  c.lineWidth = thickness
  for (const { color, points } of strokes) {
    c.strokeStyle = COLORS[color]
    c.beginPath()
    c.moveTo(points[0], points[1])
    // curve through the middle of each segment, so fast strokes don't show corners
    for (let i = 2; i < points.length - 2; i += 2)
      c.quadraticCurveTo(
        points[i],
        points[i + 1],
        (points[i] + points[i + 2]) / 2,
        (points[i + 1] + points[i + 3]) / 2
      )
    c.lineTo(points[points.length - 2], points[points.length - 1])
    c.stroke()
  }
}
