import {
  CanvasTexture,
  CustomBlending,
  LinearMipmapLinearFilter,
  Matrix4,
  Mesh,
  OneFactor,
  OneMinusSrcAlphaFactor,
  PlaneGeometry,
  Scene,
  ShaderMaterial,
  Vector2,
  Vector3,
  type PerspectiveCamera,
  type Texture,
  type WebGLRenderer
} from "three"

export type SignedInVisitor = {
  firstName?: string | null
  avatar?: string | null
}

// Measured on the scan, in metres. Check these after a rescan.
const CENTER = new Vector3(-1.921, 0.9405, 1.836)
const RIGHT = new Vector3(-1, 0, 0) // as seen by someone using the printer
const UP = new Vector3(0, 0.523, 0.852)
const SIZE = new Vector2(0.232, 0.124)
const LIFT = 0.012 // clear of the bumps in the scan
const HALO = 0.09

/** Where to stand to read it. */
export const AT_PRINTER = { x: -1.92, z: 1.44, yawDeg: 180, pitchDeg: -46 }

const WIDTH = 1024
const HEIGHT = Math.round((WIDTH * SIZE.y) / SIZE.x)
const FONT = `ui-monospace, "SF Mono", Menlo, Consolas, monospace`
const BACKGROUND = "#0b1020"
const TEXT = "#eaf0ff"
const MUTED = "#8fa3d9"

/** The printer's touchscreen, showing who is signed in. Drawn over the ASCII characters, which are too coarse for it. */
export function createPrinterScreen(
  visitor: SignedInVisitor,
  camera: PerspectiveCamera,
  depth: Texture | null,
  { turnOn }: { turnOn: boolean }
) {
  const canvas = document.createElement("canvas")
  canvas.width = WIDTH
  canvas.height = HEIGHT
  const texture = new CanvasTexture(canvas)
  texture.minFilter = LinearMipmapLinearFilter
  texture.anisotropy = 8

  let avatar: HTMLImageElement | undefined
  let time = ""
  const paint = () => {
    drawDashboard(canvas.getContext("2d")!, visitor, avatar, time)
    texture.needsUpdate = true
  }
  if (visitor.avatar) {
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
      tDepth: { value: depth },
      uResolution: { value: new Vector2() },
      uSize: { value: SIZE },
      uNear: { value: camera.near },
      uFar: { value: camera.far },
      uPower: { value: 0 }
    },
    vertexShader,
    fragmentShader,
    depthTest: false,
    depthWrite: false,
    transparent: true,
    blending: CustomBlending,
    blendSrc: OneFactor,
    blendDst: OneMinusSrcAlphaFactor
  })
  const mesh = new Mesh(
    new PlaneGeometry(SIZE.x + 2 * HALO, SIZE.y + 2 * HALO),
    material
  )
  const normal = new Vector3().crossVectors(RIGHT, UP)
  mesh.applyMatrix4(
    new Matrix4()
      .makeBasis(RIGHT, UP, normal)
      .setPosition(CENTER.clone().addScaledVector(normal, LIFT))
  )
  const scene = new Scene()
  scene.add(mesh)

  const still = matchMedia("(prefers-reduced-motion: reduce)")
  let on = turnOn ? -0.9 : 1 // seconds; waits for the lab to fade in first
  return {
    /** Call after the lab is on the canvas. */
    render(renderer: WebGLRenderer, delta: number) {
      const now = new Date().toLocaleTimeString([], {
        hour: "numeric",
        minute: "2-digit"
      })
      if (now !== time) {
        time = now
        paint()
      }
      on = still.matches ? 1 : Math.min(1, on + Math.min(delta, 0.1))
      material.uniforms.uPower.value = Math.max(0, on)
      renderer.getDrawingBufferSize(material.uniforms.uResolution.value)
      renderer.setRenderTarget(null)
      renderer.render(scene, camera)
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
  avatar: HTMLImageElement | undefined,
  time: string
) {
  const name = firstName?.toLowerCase() || "friend"
  c.fillStyle = BACKGROUND
  c.fillRect(0, 0, WIDTH, HEIGHT)
  c.textBaseline = "middle"

  c.font = `64px ${FONT}`
  c.fillStyle = MUTED
  c.textAlign = "left"
  c.fillText("labs", 48, 62)
  c.textAlign = "right"
  c.fillText(time.toLowerCase(), WIDTH - 48, 62)
  c.fillRect(0, 118, WIDTH, 4)

  const radius = 145
  const x = 48 + radius
  const y = (122 + HEIGHT) / 2
  c.save()
  c.beginPath()
  c.arc(x, y, radius, 0, Math.PI * 2)
  c.clip()
  if (avatar) {
    c.drawImage(avatar, x - radius, y - radius, 2 * radius, 2 * radius)
  } else {
    c.fillStyle = "#c9d6ff"
    c.fillRect(x - radius, y - radius, 2 * radius, 2 * radius)
    c.fillStyle = BACKGROUND
    c.font = `bold 170px ${FONT}`
    c.textAlign = "center"
    c.fillText([...name][0], x, y)
  }
  c.restore()

  const left = x + radius + 52
  const room = WIDTH - 48 - left
  c.textAlign = "left"
  c.fillStyle = TEXT
  c.font = `bold 128px ${FONT}`
  const scale = Math.min(1, room / c.measureText(name).width)
  c.font = `bold ${Math.max(56, Math.floor(128 * scale))}px ${FONT}`
  c.fillText(name, left, y - 34, room)
  c.beginPath()
  c.arc(left + 16, y + 76, 16, 0, Math.PI * 2)
  c.fillStyle = "#6ee7a0"
  c.fill()
  c.fillStyle = MUTED
  c.font = `64px ${FONT}`
  c.fillText("signed in", left + 52, y + 78)
}

const vertexShader = /* glsl */ `
varying vec2 vPlace;   // metres from the middle of the screen
varying float vDistance;
void main() {
  vPlace = position.xy;
  vec4 seen = modelViewMatrix * vec4(position, 1.0);
  vDistance = -seen.z;
  gl_Position = projectionMatrix * seen;
}`

const fragmentShader = /* glsl */ `
uniform sampler2D tScreen;
uniform highp sampler2D tDepth;
uniform vec2 uResolution;
uniform vec2 uSize;
uniform float uNear;
uniform float uFar;
uniform float uPower;
varying vec2 vPlace;
varying float vDistance;

void main() {
  // the lab has its own depth; the canvas has none
  float d = texture2D(tDepth, gl_FragCoord.xy / uResolution).r;
  float lab = uNear * uFar / (uFar - d * (uFar - uNear));
  if (lab < vDistance - 0.05) discard;

  float outside = length(max(abs(vPlace) - uSize / 2.0, 0.0));
  float light = smoothstep(0.0, 1.0, uPower);
  if (outside > 0.0) {
    float halo = pow(max(0.0, 1.0 - outside / ${HALO.toFixed(3)}), 3.0);
    gl_FragColor = vec4(vec3(0.42, 0.55, 1.0) * halo * 0.55 * light, 0.0);
    return;
  }
  vec3 color = texture2D(tScreen, vPlace / uSize + 0.5).rgb;
  // turns on with a flash, then settles
  color += 0.5 * light * (1.0 - light);
  gl_FragColor = vec4(color * light, light);
}`
