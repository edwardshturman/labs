// Compress assets/source/*.glb into public/models/. Run: bun run assets
// Uses the assembled lab.glb once Phase B has produced it, the bare room until then.
import {
  existsSync,
  mkdirSync,
  readFileSync,
  statSync,
  writeFileSync
} from "node:fs"
import { parseArgs } from "node:util"
import { NodeIO } from "@gltf-transform/core"
import { ALL_EXTENSIONS } from "@gltf-transform/extensions"
import {
  dedup,
  meshopt,
  prune,
  textureCompress,
  weld
} from "@gltf-transform/functions"
import { MeshoptDecoder, MeshoptEncoder } from "meshoptimizer"
import sharp from "sharp"

const BUDGET_MB = 8
const { values: args } = parseArgs({
  options: {
    "room-texture": { type: "string", default: "2048" },
    "object-texture": { type: "string", default: "2048" }
  }
})

await Promise.all([MeshoptDecoder.ready, MeshoptEncoder.ready])
const io = new NodeIO()
  .registerExtensions(ALL_EXTENSIONS)
  .registerDependencies({
    "meshopt.decoder": MeshoptDecoder,
    "meshopt.encoder": MeshoptEncoder
  })

/** name + extras of every node, to prove compression kept them */
const nodeSummary = (doc) =>
  doc
    .getRoot()
    .listNodes()
    .map((n) => `${n.getName()} ${JSON.stringify(n.getExtras())}`)
    .sort()

/** Texture names used by interactive objects; everything else belongs to the room. */
function objectTextures(doc) {
  const names = new Set()
  for (const node of doc.getRoot().listNodes()) {
    if (!node.getExtras().interactive) continue
    node.traverse((child) => {
      for (const prim of child.getMesh()?.listPrimitives() ?? []) {
        const tex = prim.getMaterial()?.getBaseColorTexture()
        if (tex) names.add(tex.getName())
      }
    })
  }
  return names
}

async function build(source, target) {
  const doc = await io.read(source)
  doc
    .getRoot()
    .listTextures()
    .forEach((t, i) => t.setName(`${i}-${t.getName() || "texture"}`))
  const before = nodeSummary(doc)
  const objects = objectTextures(doc)
  const pattern = (names) =>
    new RegExp(
      `^(${names.map((n) => n.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})$`
    )
  const all = doc
    .getRoot()
    .listTextures()
    .map((t) => t.getName())

  // no join() or flatten(): each object must stay its own node
  await doc.transform(
    dedup(),
    weld(),
    prune({ keepExtras: true, keepLeaves: true })
  )
  for (const [names, size, quality] of [
    [all.filter((n) => !objects.has(n)), Number(args["room-texture"]), 78],
    [all.filter((n) => objects.has(n)), Number(args["object-texture"]), 88]
  ]) {
    if (!names.length) continue
    const match = pattern(names)
    for (const t of doc
      .getRoot()
      .listTextures()
      .filter((t) => match.test(t.getName()))) {
      const image = await sharp(t.getImage(), { limitInputPixels: false })
        .resize(size, size, { fit: "inside", withoutEnlargement: true })
        .webp({ quality })
        .toBuffer()
      t.setImage(image).setMimeType("image/webp")
    }
  }
  await doc.transform(
    textureCompress({
      encoder: sharp,
      targetFormat: "webp",
      formats: /^(?!image\/webp)/
    }),
    meshopt({ encoder: MeshoptEncoder, level: "high" })
  )
  await io.write(target, doc)

  const after = nodeSummary(await io.read(target))
  if (JSON.stringify(before) !== JSON.stringify(after)) {
    console.error("Node names or extras changed during compression:", {
      before,
      after
    })
    process.exit(1)
  }
  const mb = statSync(target).size / 1e6
  console.log(
    `${target}  ${mb.toFixed(2)} MB  (${before.length} node${before.length === 1 ? "" : "s"}, names and extras intact)`
  )
  return mb
}

mkdirSync("public/models", { recursive: true })
if (existsSync("assets/source/layout.json"))
  writeFileSync(
    "config/layout.json",
    readFileSync("assets/source/layout.json", "utf8").trimEnd() + "\n"
  )
const main = ["assets/source/lab.glb", "assets/source/room.glb"].find(
  existsSync
)
if (!main)
  throw new Error("Nothing to build. Run scripts/process_scan.py first.")
let total = await build(main, "public/models/lab.glb")
if (existsSync("assets/source/lab-collision.glb"))
  total += await build(
    "assets/source/lab-collision.glb",
    "public/models/lab-collision.glb"
  )
console.log(
  `total ${total.toFixed(2)} MB of ${BUDGET_MB} MB budget (source: ${main})`
)
if (total > BUDGET_MB) process.exit(1)
