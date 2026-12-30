// Build the web models and render the previews before replacing any files.
import {
  copyFileSync,
  existsSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  renameSync,
  rmSync,
  writeFileSync
} from "node:fs"
import { basename, dirname, join } from "node:path"
import { parseArgs } from "node:util"
import { type Document, NodeIO } from "@gltf-transform/core"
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
import { capture } from "./capture"

const BUDGET_MB = 8
const { values: args } = parseArgs({
  options: {
    preview: { type: "boolean" },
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
const nodeSummary = (doc: Document) =>
  doc
    .getRoot()
    .listNodes()
    .map((n) => `${n.getName()} ${JSON.stringify(n.getExtras())}`)
    .sort()

/** Stand-in textures only. Objects separated from the scan share the room atlas. */
function objectTextures(doc: Document) {
  const names = new Set<string>()
  for (const node of doc.getRoot().listNodes()) {
    if (!node.getExtras().interactive) continue
    node.traverse((child) => {
      for (const prim of child.getMesh()?.listPrimitives() ?? []) {
        const tex = prim.getMaterial()?.getBaseColorTexture()
        if (tex) names.add(tex.getName())
      }
    })
  }
  const room = doc
    .getRoot()
    .listNodes()
    .find((node) => node.getName() === "room")
  for (const prim of room?.getMesh()?.listPrimitives() ?? []) {
    const tex = prim.getMaterial()?.getBaseColorTexture()
    if (tex) names.delete(tex.getName())
  }
  return names
}

async function build(source: string, target: string) {
  const doc = await io.read(source)
  doc
    .getRoot()
    .listTextures()
    .forEach((t, i) => t.setName(`${i}-${t.getName() || "texture"}`))
  const before = nodeSummary(doc)
  const objects = objectTextures(doc)
  const pattern = (names: string[]) =>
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
  ] as const) {
    if (!names.length) continue
    const match = pattern(names)
    for (const t of doc
      .getRoot()
      .listTextures()
      .filter((t) => match.test(t.getName()))) {
      const pixels = t.getImage()
      if (!pixels) throw new Error(`Missing image for texture ${t.getName()}`)
      const image = await sharp(pixels, { limitInputPixels: false })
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
  const bytes = await io.writeBinary(doc)

  const after = nodeSummary(await io.readBinary(bytes))
  if (JSON.stringify(before) !== JSON.stringify(after)) {
    console.error("Node names or extras changed during compression:", {
      before,
      after
    })
    process.exit(1)
  }
  const mb = bytes.length / 1e6
  console.log(
    `${target}  ${mb.toFixed(2)} MB  (${before.length} node${before.length === 1 ? "" : "s"}, names and extras intact)`
  )
  return Buffer.from(bytes)
}

// Keep each rename on the destination filesystem and roll back a partial update.
function publish(files: Record<string, Buffer>) {
  type Entry = { dir: string; path: string; previous: string | null }
  const staged: Entry[] = []
  const written: Entry[] = []
  try {
    for (const [path, bytes] of Object.entries(files)) {
      mkdirSync(dirname(path), { recursive: true })
      const dir = mkdtempSync(join(dirname(path), ".publish-"))
      const previous = existsSync(path) ? join(dir, "previous") : null
      staged.push({ dir, path, previous })
      writeFileSync(join(dir, "next"), bytes)
      if (previous) copyFileSync(path, previous)
    }
    for (const entry of staged) {
      renameSync(join(entry.dir, "next"), entry.path)
      written.push(entry)
    }
  } catch (error) {
    for (const { path, previous } of written.reverse()) {
      if (previous) renameSync(previous, path)
      else rmSync(path, { force: true })
    }
    throw error
  } finally {
    for (const { dir } of staged) rmSync(dir, { recursive: true, force: true })
  }
}

const models: Record<string, Buffer> = {}
const paths = ["public/models/lab.glb", "public/models/lab-collision.glb"]
// served only to signed-in visitors, so the previews do without
if (!args.preview) paths.push("models/extras.glb")
for (const path of paths) {
  models[path] = args.preview
    ? readFileSync(path)
    : await build(`assets/source/${basename(path)}`, path)
}

if (!args.preview) {
  const total =
    Object.values(models).reduce((sum, bytes) => sum + bytes.length, 0) / 1e6
  console.log(`total ${total.toFixed(2)} MB of ${BUDGET_MB} MB budget`)
  if (total > BUDGET_MB) process.exit(1)
}

const images = await capture(models)
publish(args.preview ? images : { ...models, ...images })
console.log("Updated both fallback frames and the Open Graph image.")
