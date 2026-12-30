import { createHmac } from "node:crypto"
import { SignJWT } from "jose"
import { getLabVisitor } from "@/auth"
import { TOKEN_AUDIENCE } from "@/lib/whiteboard/protocol"

const secret = process.env.WHITEBOARD_SECRET?.trim()

/** Lets an approved visitor draw on the whiteboard for the next ten minutes. The page asks again before that's over. */
export async function GET() {
  if (!secret) return new Response(null, { status: 503 })
  const visitor = await getLabVisitor()
  if (!visitor) return new Response(null, { status: 403 })
  // Everyone's browser gets the authors of the strokes, so sign them with something that doesn't give away the address.
  const author = createHmac("sha256", secret)
    .update(`author:${visitor.email.toLowerCase()}`)
    .digest("base64url")
    .slice(0, 16)
  const token = await new SignJWT({ name: visitor.firstName ?? null })
    .setProtectedHeader({ alg: "HS256" })
    .setSubject(author)
    .setAudience(TOKEN_AUDIENCE)
    .setExpirationTime("10m")
    .sign(new TextEncoder().encode(secret))
  return Response.json(
    { token },
    { headers: { "Cache-Control": "private, no-store" } }
  )
}
