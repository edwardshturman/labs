import { Mesh, Vector3, type Object3D } from "three"
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js"
import { MeshoptDecoder } from "three/addons/libs/meshopt_decoder.module.js"
import layout from "@/config/layout.json"
import { Collider } from "./collider"

/** @param extras has no collision mesh of its own: its boxes, marked `solid`, are simple enough to use directly */
export async function loadCollider(
  url: string,
  extras: Promise<Object3D | null>
) {
  const [{ scene }, extraScene] = await Promise.all([
    new GLTFLoader().setMeshoptDecoder(MeshoptDecoder).loadAsync(url),
    extras
  ])
  const triangles: number[] = []
  const corner = new Vector3()
  const add = (node: Object3D) => {
    if (!(node instanceof Mesh)) return
    const {
      index,
      attributes: { position }
    } = node.geometry
    // positions are compressed to integers; the node's matrix turns them back into metres
    for (let i = 0; i < (index?.count ?? position.count); i++) {
      corner
        .fromBufferAttribute(position, index ? index.getX(i) : i)
        .applyMatrix4(node.matrixWorld)
      triangles.push(corner.x, corner.y, corner.z)
    }
  }
  scene.updateMatrixWorld(true)
  scene.traverse(add)
  extraScene?.updateMatrixWorld(true)
  extraScene?.traverse((node) => {
    if (node.userData.solid) node.traverse(add)
  })
  return new Collider(triangles, layout.barriers)
}
