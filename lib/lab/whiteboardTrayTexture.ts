import {
  CanvasTexture,
  LinearMipmapLinearFilter,
  MathUtils,
  SRGBColorSpace
} from "three"

const WIDTH = 2048
const HEIGHT = 192
/** How much of the texture is the top of the tray. Its front is below. */
export const TOP = 0.625

/** Worn aluminium, after the photos of the real one: a lip along the glass, dust in the crease, and a rounded edge. */
export function createTrayTexture() {
  const canvas = document.createElement("canvas")
  canvas.width = WIDTH
  canvas.height = HEIGHT
  const c = canvas.getContext("2d")!
  MathUtils.seededRandom(7) // so it's the same every time
  const random = (from: number, to: number) =>
    from + (to - from) * MathUtils.seededRandom()

  const front = HEIGHT * TOP
  const crease = front * 0.24
  const shade = (from: number, to: number, stops: [number, string][]) => {
    const gradient = c.createLinearGradient(0, from, 0, to)
    for (const [at, color] of stops) gradient.addColorStop(at, color)
    c.fillStyle = gradient
    c.fillRect(0, from, WIDTH, to - from)
  }
  shade(0, crease, [
    [0, "#77757b"],
    [0.2, "#a29fa6"],
    [1, "#9a979e"]
  ])
  shade(crease, front, [
    [0, "#7c7a80"],
    [0.25, "#8b898f"],
    [0.85, "#96949a"],
    [1, "#b9b9be"]
  ])
  shade(front, HEIGHT, [
    [0, "#cbcbd0"],
    [0.1, "#a5a5aa"],
    [0.17, "#5c5a60"],
    [0.27, "#7d7a81"],
    [0.5, "#918e95"],
    [1, "#9b979e"]
  ])

  // smudges
  for (let i = 0; i < 260; i++) {
    const size = random(20, 110)
    c.save()
    c.translate(random(0, WIDTH), random(0, HEIGHT))
    c.scale(1, random(0.1, 0.3))
    const smudge = c.createRadialGradient(0, 0, 0, 0, 0, size)
    const tone = random(0, 1) < 0.55 ? "50, 46, 56" : "225, 222, 230"
    smudge.addColorStop(0, `rgba(${tone}, ${random(0.05, 0.16)})`)
    smudge.addColorStop(1, `rgba(${tone}, 0)`)
    c.fillStyle = smudge
    c.fillRect(-size, -size, 2 * size, 2 * size)
    c.restore()
  }
  // brushed along its length
  for (let i = 0; i < 900; i++) {
    const tone = random(0, 1) < 0.5 ? "40, 38, 44" : "235, 235, 240"
    c.fillStyle = `rgba(${tone}, ${random(0.02, 0.09)})`
    c.fillRect(random(-200, WIDTH), random(0, HEIGHT), random(60, 500), 1)
  }
  // what's been wiped off the board
  const dust = (x: number, y: number, size: number) => {
    c.fillStyle = `rgba(38, 34, 42, ${random(0.25, 0.75)})`
    c.beginPath()
    c.ellipse(x, y, size * random(1, 2.2), size, 0, 0, 2 * Math.PI)
    c.fill()
  }
  for (let i = 0; i < 900; i++) {
    const near = random(-1, 1) * random(0, 1)
    dust(random(0, WIDTH), crease + 5 * near, random(0.4, 1.5))
  }
  for (let i = 0; i < 90; i++)
    dust(random(0, WIDTH), random(crease, front * 0.93), random(0.4, 1.3))

  const texture = new CanvasTexture(canvas)
  texture.colorSpace = SRGBColorSpace
  texture.minFilter = LinearMipmapLinearFilter
  texture.anisotropy = 8
  return texture
}
