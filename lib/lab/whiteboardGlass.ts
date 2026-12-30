import { Group, type Mesh, type Object3D } from "three"

/** The front of the whiteboard's glass: a group to hang things on, in metres from its bottom left corner. z points into
 *  the room. */
export function findGlass(whiteboard: Object3D) {
  // its front faces z before the board is hung on the wall
  const { geometry } = whiteboard as Mesh
  geometry.computeBoundingBox()
  const { min, max } = geometry.boundingBox!
  const group = new Group()
  whiteboard.updateWorldMatrix(true, false)
  whiteboard.matrixWorld.decompose(
    group.position,
    group.quaternion,
    group.scale
  )
  const width = (max.x - min.x) * group.scale.x
  const height = (max.y - min.y) * group.scale.y
  group.scale.setScalar(1)
  group.position.copy(min).setZ(max.z).applyMatrix4(whiteboard.matrixWorld)
  group.updateMatrixWorld()
  return { group, width, height }
}

export type Glass = ReturnType<typeof findGlass>
