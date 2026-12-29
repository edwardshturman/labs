import { Mesh, Vector3 } from "three"
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js"
import { MeshoptDecoder } from "three/addons/libs/meshopt_decoder.module.js"
import layout from "@/config/layout.json"
import { Collider } from "./collider"
import { fetchModel } from "./fetchModel"

export async function loadCollider(url: string) {
  const { scene } = await new GLTFLoader()
    .setMeshoptDecoder(MeshoptDecoder)
    .parseAsync(await fetchModel(url), "")
  scene.updateMatrixWorld(true)
  const triangles: number[] = []
  const corner = new Vector3()
  scene.traverse((node) => {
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
    node.geometry.dispose()
  })
  return new Collider(triangles, layout.barriers)
}
