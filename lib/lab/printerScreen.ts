import {
  CanvasTexture,
  Color,
  CustomBlending,
  Euler,
  LinearMipmapLinearFilter,
  Matrix4,
  Mesh,
  OneFactor,
  ShaderMaterial,
  SRGBColorSpace,
  Vector3,
  ZeroFactor,
  type Object3D
} from "three"
import { DecalGeometry } from "three/addons/geometries/DecalGeometry.js"

export type SignedInVisitor = {
  firstName?: string | null
  avatar?: string | null
}

// Measured on the scan, in metres. Check these after a rescan.
const CENTER = new Vector3(-1.9205, 0.9405, 1.836)
const RIGHT = new Vector3(-1, 0, 0) // as seen by someone using the printer
const UP = new Vector3(0, 0.523, 0.852).normalize()
const SIZE = new Vector3(0.246, 0.14, 0.06) // the screen, 4 mm around it to fade out in, and the depth of its bumps
const CORNER = 0.008
const FEATHER = 0.006

/** Where to stand to read it. */
export const AT_PRINTER = { x: -1.92, z: 1.44, yawDeg: 180, pitchDeg: -46 }

const WIDTH = 1086
const HEIGHT = Math.round((WIDTH * SIZE.y) / SIZE.x)
const FONT = `ui-monospace, "SF Mono", Menlo, Consolas, monospace`
const BACKGROUND = "#121212"
const TEXT = "#ffffff"
const MUTED = "#a8a8a4"

/** The printer's touchscreen. Shows who is signed in; otherwise it's off. */
export function createPrinterScreen(
  printer: Object3D,
  visitor: SignedInVisitor | undefined,
  { turnOn }: { turnOn: boolean }
) {
  const canvas = document.createElement("canvas")
  canvas.width = WIDTH
  canvas.height = HEIGHT
  const texture = new CanvasTexture(canvas)
  texture.colorSpace = SRGBColorSpace
  texture.minFilter = LinearMipmapLinearFilter
  texture.anisotropy = 8

  let avatar: HTMLImageElement | undefined
  const paint = () => {
    if (!visitor) return
    drawDashboard(canvas.getContext("2d")!, visitor, avatar)
    texture.needsUpdate = true
  }
  paint()
  if (visitor?.avatar) {
    const image = new Image()
    image.crossOrigin = "anonymous" // or WebGL refuses it
    image.referrerPolicy = "no-referrer"
    image.onload = () => {
      avatar = image
      paint()
    }
    image.src = visitor.avatar
  }

  const material = new ShaderMaterial({
    uniforms: {
      tScreen: { value: texture },
      uOff: { value: new Color(BACKGROUND) },
      uPower: { value: 0 }
    },
    vertexShader,
    fragmentShader,
    transparent: true,
    // blends in like normal, but leaves the scene's alpha alone: it marks what glows
    blending: CustomBlending,
    blendSrcAlpha: ZeroFactor,
    blendDstAlpha: OneFactor
  })
  // projected onto the scan, which isn't flat, so it stays in place from every angle
  const facing = new Euler().setFromRotationMatrix(
    new Matrix4().makeBasis(RIGHT, UP, RIGHT.clone().cross(UP))
  )
  printer.updateWorldMatrix(true, false)
  const mesh = new Mesh(
    new DecalGeometry(printer as Mesh, CENTER, facing, SIZE),
    material
  )

  const still = matchMedia("(prefers-reduced-motion: reduce)")
  let on = turnOn ? -0.9 : 1 // seconds; waits for the lab to fade in first
  return {
    mesh,
    update(delta: number) {
      if (!visitor) return
      on = still.matches ? 1 : Math.min(1, on + Math.min(delta, 0.1))
      material.uniforms.uPower.value = Math.max(0, on)
    },
    dispose() {
      texture.dispose()
      material.dispose()
      mesh.geometry.dispose()
    }
  }
}

function drawDashboard(
  c: CanvasRenderingContext2D,
  { firstName }: SignedInVisitor,
  avatar: HTMLImageElement | undefined
) {
  const name = firstName?.toLowerCase() || "friend"
  c.fillStyle = BACKGROUND
  c.fillRect(0, 0, WIDTH, HEIGHT)
  c.textBaseline = "middle"

  const margin = 48
  const gap = 56
  const radius = 175
  const status = "signed in"
  const statusFont = `76px ${FONT}`
  const statusIndent = 60 // past the dot
  const room = WIDTH - 2 * margin - 2 * radius - gap
  c.font = `bold 160px ${FONT}`
  const size = Math.floor(160 * Math.min(1, room / c.measureText(name).width))
  const nameFont = `bold ${size}px ${FONT}`
  c.font = nameFont
  const nameWidth = c.measureText(name).width
  c.font = statusFont
  const textWidth = Math.max(
    nameWidth,
    statusIndent + c.measureText(status).width
  )

  // the photo and text are centered together
  const x = (WIDTH - gap - textWidth) / 2
  const y = HEIGHT / 2
  c.save()
  c.beginPath()
  c.arc(x, y, radius, 0, Math.PI * 2)
  c.clip()
  if (avatar) {
    c.drawImage(avatar, x - radius, y - radius, 2 * radius, 2 * radius)
  } else {
    c.fillStyle = "#d8d8d4"
    c.fillRect(x - radius, y - radius, 2 * radius, 2 * radius)
    c.fillStyle = BACKGROUND
    c.font = `bold 200px ${FONT}`
    c.textAlign = "center"
    c.fillText([...name][0], x, y)
  }
  c.restore()

  const left = x + radius + gap
  c.textAlign = "left"
  c.fillStyle = TEXT
  c.font = nameFont
  c.fillText(name, left, y - 48)
  c.beginPath()
  c.arc(left + 20, y + 84, 20, 0, Math.PI * 2)
  c.fillStyle = "#6fdc8c"
  c.fill()
  c.fillStyle = MUTED
  c.font = statusFont
  c.fillText(status, left + statusIndent, y + 86)
}

const vertexShader = /* glsl */ `
varying vec2 vUv;
void main() {
  vUv = uv;
  vec4 seen = modelViewMatrix * vec4(position, 1.0);
  gl_Position = projectionMatrix * seen;
  // the scan is in exactly the same place, so test a little nearer
  vec4 nearer = projectionMatrix * vec4(seen.xyz * (1.0 - 0.005 / length(seen.xyz)), 1.0);
  gl_Position.z = nearer.z / nearer.w * gl_Position.w;
}`

const fragmentShader = /* glsl */ `
const vec2 SIZE = vec2(${SIZE.x}, ${SIZE.y}); // metres
const float CORNER = ${CORNER};
const float FEATHER = ${FEATHER};
uniform sampler2D tScreen;
uniform vec3 uOff;
uniform float uPower;
varying vec2 vUv;
void main() {
  // round and soften the edge, which would otherwise cut into the printer's body
  vec2 corner = abs(vUv - 0.5) * SIZE - SIZE / 2.0 + CORNER;
  float inside = CORNER - length(max(corner, 0.0)) - min(max(corner.x, corner.y), 0.0);
  float edge = smoothstep(0.0, FEATHER, inside);
  vec3 color = mix(uOff, texture2D(tScreen, vUv).rgb, smoothstep(0.0, 1.0, uPower));
  gl_FragColor = vec4(color, edge);
}`
