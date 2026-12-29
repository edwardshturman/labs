import { BlendFunction, Effect } from "postprocessing"
import {
  Color,
  HalfFloatType,
  Mesh,
  NearestFilter,
  OrthographicCamera,
  PlaneGeometry,
  Scene,
  ShaderMaterial,
  Uniform,
  Vector2,
  WebGLRenderTarget,
  type PerspectiveCamera,
  type Texture,
  type WebGLRenderer
} from "three"
import { createGlyphAtlas } from "./glyphs"
import type { AsciiParams } from "./params"

/** Reduces the scene to one texel per character cell: rgb = mean color, a = edge direction (0 = none). */
const cellShader = /* glsl */ `
uniform sampler2D tScene;
uniform highp sampler2D tDepth;
uniform vec2 uResolution;   // canvas, device px
uniform vec2 uCell;         // cell, device px
uniform float uNear;
uniform float uFar;
uniform bool uEdges;
uniform float uDepthEdge;
uniform float uColorEdge;

// 1 / distance is linear in screen space across any flat surface, so its second
// derivative is zero on walls and desks at any angle and only responds to creases and silhouettes.
float inverseDepth(vec2 px) {
  float d = texture2D(tDepth, clamp(px / uResolution, 0.0, 1.0)).r;
  return (uFar - d * (uFar - uNear)) / (uFar * uNear);
}
float lum(vec2 px) {
  vec3 c = texture2D(tScene, clamp(px / uResolution, 0.0, 1.0)).rgb;
  return pow(max(dot(c, vec3(0.2126, 0.7152, 0.0722)), 0.0), 0.4545);
}
// angle of the line itself -> 1 '-', 2 '/', 3 '|', 4 '\\'
float direction(float across) {
  float a = mod(degrees(across) + 90.0, 180.0);
  if (a < 27.0 || a > 153.0) return 1.0;
  if (a < 76.0) return 2.0;
  if (a < 104.0) return 3.0;
  return 4.0;
}

void main() {
  // cells are counted from the top-left, like text
  vec2 cell = floor(gl_FragCoord.xy);
  vec2 origin = vec2(cell.x * uCell.x, uResolution.y - (cell.y + 1.0) * uCell.y);
  vec3 color = vec3(0.0);
  for (int y = 0; y < 4; y++)
    for (int x = 0; x < 3; x++)
      color += texture2D(tScene, clamp((origin + uCell * (vec2(x, y) + 0.5) / vec2(3.0, 4.0)) / uResolution, 0.0, 1.0)).rgb;
  color /= 12.0;

  float edge = 0.0;
  // nothing to outline where the scene has faded to black
  if (uEdges && max(color.r, max(color.g, color.b)) > 0.002) {
    vec2 c = origin + uCell * 0.5;
    float s = uCell.y * 0.6;      // equal px in x and y, so angles are true screen angles
    float z[9];
    float l[9];
    for (int i = 0; i < 9; i++) {
      vec2 p = c + s * vec2(float(i % 3) - 1.0, float(i / 3) - 1.0);
      z[i] = inverseDepth(p);
      l[i] = lum(p);
    }
    float zxx = z[3] + z[5] - 2.0 * z[4];
    float zyy = z[1] + z[7] - 2.0 * z[4];
    float zxy = (z[8] + z[0] - z[6] - z[2]) * 0.25;
    float bend = (zxx + zyy) / z[4];
    // negative: the near side of a silhouette or an outside corner; positive also covers the
    // far side of silhouettes, which would double every outline, so it needs a gentle bend
    float jump = max(max(z[3], z[5]), max(z[1], z[7])) / z[4] - 1.0;
    float depthEdge = bend < 0.0 ? -bend : (jump < 0.12 ? bend : 0.0);

    vec2 g = vec2(l[2] + 2.0 * l[5] + l[8] - l[0] - 2.0 * l[3] - l[6],
                  l[6] + 2.0 * l[7] + l[8] - l[0] - 2.0 * l[1] - l[2]) * 0.25;

    if (depthEdge > uDepthEdge) {
      float across = 0.5 * atan(2.0 * zxy, zxx - zyy);
      if (zxx + zyy < 0.0) across += 1.5707963;   // follow the axis with the strongest curvature
      edge = direction(across);
    } else if (length(g) > uColorEdge) {
      edge = direction(atan(g.y, g.x));
    }
  }
  gl_FragColor = vec4(color, edge);
}`

const asciiShader = /* glsl */ `
uniform sampler2D tCells;
uniform sampler2D tGlyphs;
uniform vec2 uCell;
uniform vec2 uGrid;
uniform float uRampLength;
uniform float uGlyphCount;
uniform bool uSampled;
uniform vec3 uForeground;
uniform vec3 uBackground;
uniform vec4 uTone;           // black, white, contrast, gamma
uniform float uSaturation;
uniform float uGlyphBrightness;
uniform float uFill;
uniform float uEdgeBoost;
uniform float uObjectGlow;
uniform float uPixelRatio;
uniform sampler2D tScene;
uniform bool uBypass;

// Blur the visible object mask. Only partial coverage lights up, peaking at the silhouette.
float halo(vec2 uv) {
  vec2 d = 1.6 * uPixelRatio / resolution;
  float coverage = (4.0 * texture2D(tScene, uv).a
    + texture2D(tScene, uv + d).a + texture2D(tScene, uv - d).a
    + texture2D(tScene, uv + vec2(d.x, -d.y)).a
    + texture2D(tScene, uv + vec2(-d.x, d.y)).a) / 8.0;
  float rim = 4.0 * coverage * (1.0 - coverage);
  return rim * rim;
}

void mainImage(const in vec4 inputColor, const in vec2 uv, out vec4 outputColor) {
  if (uBypass) {
    outputColor = vec4(texture2D(tScene, uv).rgb, 1.0);
    return;
  }
  vec2 px = vec2(uv.x, 1.0 - uv.y) * resolution;
  vec2 cell = floor(px / uCell);
  vec2 inside = floor(px - cell * uCell);
  vec4 data = texture2D(tCells, (cell + 0.5) / uGrid);

  float l = pow(max(dot(data.rgb, vec3(0.2126, 0.7152, 0.0722)), 0.0), 0.4545);
  float t = clamp((l - uTone.x) / max(uTone.y - uTone.x, 0.001), 0.0, 1.0);
  t = clamp((t - 0.5) * uTone.z + 0.5, 0.0, 1.0);
  t = pow(t, uTone.w);

  float glyph = floor(t * (uRampLength - 1.0) + 0.5);
  float boost = 1.0;
  if (data.a > 0.5) {
    glyph = uRampLength + floor(data.a + 0.5) - 1.0;
    boost = uEdgeBoost;
  }
  float ink = texture2D(tGlyphs, vec2((glyph * uCell.x + inside.x + 0.5) / (uGlyphCount * uCell.x), (inside.y + 0.5) / uCell.y)).r;

  vec3 color = uForeground;
  if (uSampled) {
    float grey = dot(data.rgb, vec3(0.2126, 0.7152, 0.0722));
    color = max(mix(vec3(grey), data.rgb, uSaturation), 0.0);
    // the glyph already carries the brightness, so lift its color part-way to full
    float peak = max(max(color.r, color.g), max(color.b, 0.0001));
    color = color / peak * mix(peak, 1.0, uGlyphBrightness * smoothstep(0.0, 0.05, peak));
  }
  vec3 ascii = mix(uBackground + color * uFill * t, color * boost, ink);
  if (uObjectGlow > 0.0) ascii = mix(ascii, vec3(1.0), uObjectGlow * halo(uv));
  outputColor = vec4(ascii, 1.0);
}`

export class AsciiEffect extends Effect {
  private readonly cells: WebGLRenderTarget
  private readonly cellMaterial: ShaderMaterial
  private readonly quad: Mesh
  private readonly quadScene = new Scene()
  private readonly quadCamera = new OrthographicCamera(-1, 1, 1, -1, 0, 1)
  private readonly size = new Vector2(1, 1)
  private atlasKey = ""

  constructor(
    scene: { texture: Texture; depthTexture: Texture | null },
    private readonly labCamera: PerspectiveCamera,
    private readonly pixelRatio: () => number
  ) {
    const cells = new WebGLRenderTarget(1, 1, {
      type: HalfFloatType,
      minFilter: NearestFilter,
      magFilter: NearestFilter,
      depthBuffer: false
    })
    super("AsciiEffect", asciiShader, {
      blendFunction: BlendFunction.SRC,
      uniforms: new Map<string, Uniform>([
        ["tCells", new Uniform(cells.texture)],
        ["tGlyphs", new Uniform(null)],
        ["uCell", new Uniform(new Vector2(6, 10))],
        ["uGrid", new Uniform(new Vector2(1, 1))],
        ["uRampLength", new Uniform(1)],
        ["uGlyphCount", new Uniform(1)],
        ["uSampled", new Uniform(true)],
        ["uForeground", new Uniform(new Color())],
        ["uBackground", new Uniform(new Color())],
        ["uTone", new Uniform([0, 1, 1, 1])],
        ["uSaturation", new Uniform(1)],
        ["uGlyphBrightness", new Uniform(0)],
        ["uFill", new Uniform(0)],
        ["uEdgeBoost", new Uniform(1)],
        ["uObjectGlow", new Uniform(0)],
        ["uPixelRatio", new Uniform(1)],
        ["tScene", new Uniform(scene.texture)],
        ["uBypass", new Uniform(false)]
      ])
    })
    this.cells = cells
    this.cellMaterial = new ShaderMaterial({
      vertexShader:
        "void main() { gl_Position = vec4(position.xy, 0.0, 1.0); }",
      fragmentShader: cellShader,
      depthTest: false,
      depthWrite: false,
      uniforms: {
        tScene: { value: scene.texture },
        tDepth: { value: scene.depthTexture },
        uResolution: { value: this.size },
        uCell: { value: this.uniforms.get("uCell")!.value },
        uNear: { value: labCamera.near },
        uFar: { value: labCamera.far },
        uEdges: { value: true },
        uDepthEdge: { value: 1 },
        uColorEdge: { value: 1 }
      }
    })
    this.quad = new Mesh(new PlaneGeometry(2, 2), this.cellMaterial)
    this.quad.frustumCulled = false
    this.quadScene.add(this.quad)
  }

  /** Shows the scene itself instead of characters. */
  set bypass(on: boolean) {
    this.uniforms.get("uBypass")!.value = on
  }

  /** Cell size in device pixels. */
  get cell() {
    return this.uniforms.get("uCell")!.value as Vector2
  }

  /** The cells of the last frame, top row first: linear color and edge direction, as half floats. */
  readCells(renderer: WebGLRenderer) {
    const { width: cols, height: rows } = this.cells
    const data = new Uint16Array(cols * rows * 4)
    renderer.readRenderTargetPixels(this.cells, 0, 0, cols, rows, data)
    return { cols, rows, data }
  }

  /** Push the current parameters into the shaders. Call after changing any of them. */
  apply(params: AsciiParams, mobile: boolean) {
    const u = this.uniforms
    u.get("uSampled")!.value = params.colorMode === "sampled"
    ;(u.get("uForeground")!.value as Color).set(params.foreground)
    ;(u.get("uBackground")!.value as Color).set(params.background)
    u.get("uTone")!.value = [
      params.black,
      params.white,
      params.contrast,
      params.gamma
    ]
    u.get("uSaturation")!.value = params.saturation
    u.get("uGlyphBrightness")!.value = params.glyphBrightness
    u.get("uFill")!.value = params.fill
    u.get("uEdgeBoost")!.value = params.edgeBoost
    u.get("uObjectGlow")!.value = params.objectGlow
    u.get("uPixelRatio")!.value = this.pixelRatio()
    const c = this.cellMaterial.uniforms
    c.uEdges.value = params.edges
    c.uDepthEdge.value = params.depthEdge
    c.uColorEdge.value = params.colorEdge

    const cellH = Math.max(
      4,
      Math.round(
        (mobile ? params.cellSizeMobile : params.cellSize) * this.pixelRatio()
      )
    )
    const cellW = Math.max(2, Math.round(cellH * 0.6))
    ;(u.get("uCell")!.value as Vector2).set(cellW, cellH)
    const key = `${params.ramp}|${cellW}|${cellH}`
    if (key !== this.atlasKey) {
      this.atlasKey = key
      ;(u.get("tGlyphs")!.value as Texture | null)?.dispose()
      const atlas = createGlyphAtlas(params.ramp, cellW, cellH)
      u.get("tGlyphs")!.value = atlas.texture
      u.get("uRampLength")!.value = atlas.rampLength
      u.get("uGlyphCount")!.value = atlas.count
    }
    this.resizeGrid()
  }

  private resizeGrid() {
    const cell = this.uniforms.get("uCell")!.value as Vector2
    const grid = this.uniforms.get("uGrid")!.value as Vector2
    grid.set(Math.ceil(this.size.x / cell.x), Math.ceil(this.size.y / cell.y))
    this.cells.setSize(grid.x, grid.y)
  }

  override setSize(width: number, height: number) {
    this.size.set(width, height)
    this.resizeGrid()
  }

  override update(renderer: WebGLRenderer) {
    this.cellMaterial.uniforms.uNear.value = this.labCamera.near
    this.cellMaterial.uniforms.uFar.value = this.labCamera.far
    const previous = renderer.getRenderTarget()
    renderer.setRenderTarget(this.cells)
    renderer.render(this.quadScene, this.quadCamera)
    renderer.setRenderTarget(previous)
  }

  override dispose() {
    ;(this.uniforms.get("tGlyphs")!.value as Texture | null)?.dispose()
    this.cells.dispose()
    this.cellMaterial.dispose()
    this.quad.geometry.dispose()
    super.dispose()
  }
}
