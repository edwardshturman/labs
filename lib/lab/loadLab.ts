import {
  MathUtils,
  Mesh,
  MeshBasicMaterial,
  MeshLambertMaterial,
  type MeshStandardMaterial,
  type Object3D
} from "three"
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js"
import { MeshoptDecoder } from "three/addons/libs/meshopt_decoder.module.js"
import cameraConfig from "@/config/camera.json"
import layout from "@/config/layout.json"
import objects from "@/config/objects.json"

const objectSettings = new Map(Object.entries(objects))
type ObjectSettings = { label: string; activate?: () => void }

// The hallway is a ragged backdrop: fade it to black behind the door, which the ASCII pass draws as blank cells.
// How far you can see into it depends on how close you are to the door.
const door = layout.barriers
  .map(({ a, b }) => ({ x: (a.x + b.x) / 2, z: (a.z + b.z) / 2 }))
  .reduce((back, barrier) => (barrier.z > back.z ? barrier : back))
const FADE_START = 0.1 // metres behind the door
const fadeEnd = { value: door.z + cameraConfig.hallway.farReach }

// The lab is opaque, so scene alpha can mark the visible surfaces that glow.
function labMaterial<T extends MeshBasicMaterial | MeshLambertMaterial>(
  material: T,
  glow: { value: number }
): T {
  material.onBeforeCompile = (shader) => {
    shader.uniforms.uFadeEnd = fadeEnd
    shader.uniforms.uGlowMask = glow
    shader.vertexShader = shader.vertexShader
      .replace("#include <common>", "#include <common>\nvarying float vLabZ;")
      .replace(
        "#include <project_vertex>",
        "#include <project_vertex>\nvLabZ = (modelMatrix * vec4(transformed, 1.0)).z;"
      )
    shader.fragmentShader = shader.fragmentShader
      .replace(
        "#include <common>",
        "#include <common>\nvarying float vLabZ;\nuniform float uFadeEnd;\nuniform float uGlowMask;"
      )
      .replace(
        "#include <opaque_fragment>",
        `#include <opaque_fragment>
         gl_FragColor.rgb *= 1.0 - smoothstep(${(door.z + FADE_START).toFixed(3)}, uFadeEnd, vLabZ);
         gl_FragColor.a = uGlowMask;`
      )
  }
  return material
}

export interface Lab {
  root: Object3D
  interactiveObjects: Map<string, Object3D>
  glowingObjects: Map<Object3D, ObjectSettings>
  setUnlit(unlit: boolean): void
  /** Turns the glow of an interactive object off, and back on. */
  setGlow(object: Object3D, on: boolean): void
  /** Call every frame with where the visitor stands. */
  fadeHallway(from: { x: number; z: number }): void
  dispose(): void
}

const EXTRAS_TIMEOUT = 6_500

/** Only for signed-in visitors. The lab still works without them, e.g. if the session just ended or they take too long. */
export async function loadExtras(
  url: string,
  signal: AbortSignal
): Promise<Object3D | null> {
  try {
    const response = await fetch(url, {
      signal: AbortSignal.any([signal, AbortSignal.timeout(EXTRAS_TIMEOUT)])
    })
    if (!response.ok) throw new Error(`${url}: ${response.status}`)
    const loader = new GLTFLoader().setMeshoptDecoder(MeshoptDecoder)
    return (await loader.parseAsync(await response.arrayBuffer(), "")).scene
  } catch (error) {
    if (!signal.aborted) console.warn(error)
    return null
  }
}

export async function loadLab(
  url: string,
  onProgress: (fraction: number) => void,
  actions: Record<string, (() => void) | undefined>,
  extras: Promise<Object3D | null>
): Promise<Lab> {
  const loader = new GLTFLoader().setMeshoptDecoder(MeshoptDecoder)
  const [{ scene: root }, extraScene] = await Promise.all([
    loader.loadAsync(url, (e) => {
      // the server compresses the file, so its Content-Length is missing or too small
      onProgress(Math.min(1, e.loaded / __LAB_BYTES__))
    }),
    extras
  ])
  if (extraScene) root.add(extraScene)

  const interactiveObjects = new Map<string, Object3D>()
  const glowingObjects = new Map<Object3D, ObjectSettings>()
  const surfaces: {
    mesh: Mesh
    glow: { value: number }
    unlit: MeshBasicMaterial
    lit: MeshLambertMaterial | null
  }[] = []
  root.traverse((node) => {
    if (node.userData.interactive) {
      const id = node.userData.objectId
      interactiveObjects.set(id, node)
      const settings = objectSettings.get(id)
      const activate = settings && actions[settings.action]
      if (settings?.glow && (!settings.action || activate)) {
        const target = { label: settings.label, activate }
        node.traverse((child) => glowingObjects.set(child, target))
      }
    }
    if (node instanceof Mesh) {
      // the scan has the room's own lighting baked into its texture
      const source = node.material as MeshStandardMaterial
      // (modeled objects carry theirs as vertex colors)
      const { map, color, side, vertexColors } = source
      const glow = { value: glowingObjects.has(node) ? 1 : 0 }
      const unlit = labMaterial(
        new MeshBasicMaterial({ map, color, side, vertexColors }),
        glow
      )
      node.material = unlit
      surfaces.push({ mesh: node, glow, unlit, lit: null })
      source.dispose()
    }
  })

  return {
    root,
    interactiveObjects,
    glowingObjects,
    setUnlit(unlit) {
      for (const s of surfaces) {
        if (!unlit && !s.lit) {
          if (!s.mesh.geometry.attributes.normal)
            s.mesh.geometry.computeVertexNormals()
          const { map, color, side, vertexColors } = s.unlit
          s.lit = labMaterial(
            new MeshLambertMaterial({ map, color, side, vertexColors }),
            s.glow
          )
        }
        s.mesh.material = unlit ? s.unlit : s.lit!
      }
    },
    setGlow(object, on) {
      for (const { mesh, glow } of surfaces)
        if (mesh === object || mesh.parent === object) glow.value = on ? 1 : 0
    },
    fadeHallway({ x, z }) {
      const { nearDistance, farDistance, nearReach, farReach } =
        cameraConfig.hallway
      const away = MathUtils.smoothstep(
        Math.hypot(x - door.x, z - door.z),
        nearDistance,
        farDistance
      )
      fadeEnd.value =
        door.z +
        Math.max(FADE_START + 0.01, MathUtils.lerp(nearReach, farReach, away))
    },
    dispose() {
      for (const s of surfaces) {
        s.mesh.geometry.dispose()
        s.unlit.map?.dispose()
        s.unlit.dispose()
        s.lit?.dispose()
      }
    }
  }
}
