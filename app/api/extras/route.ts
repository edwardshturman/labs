import { readFile } from "node:fs/promises"
import { join } from "node:path"
import { getLabVisitor } from "@/auth"

/** The part of the lab that only signed-in visitors see. Kept out of `public/`, which serves everyone. */
export async function GET() {
  if (!(await getLabVisitor())) return new Response(null, { status: 403 })
  const model = await readFile(join(process.cwd(), "models/extras.glb"))
  return new Response(model, {
    headers: {
      "Content-Type": "model/gltf-binary",
      "Cache-Control": "private, no-store"
    }
  })
}
