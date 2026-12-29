import "server-only"
import { io } from "next/cache"
import NextAuth, { getServerSession, type NextAuthOptions } from "next-auth"
import Google from "next-auth/providers/google"

const clientId = process.env.GOOGLE_CLIENT_ID?.trim()
const clientSecret = process.env.GOOGLE_CLIENT_SECRET?.trim()
const secret = process.env.NEXTAUTH_SECRET?.trim()
const allowedEmails = new Set(
  (process.env.AUTH_ALLOWED_EMAILS ?? "")
    .split(",")
    .map((email) => email.trim().toLowerCase())
    .filter(Boolean)
)

function isAllowed(email?: string | null) {
  return !!email && allowedEmails.has(email.toLowerCase())
}

const options = {
  secret,
  pages: { signIn: "/", error: "/" },
  providers:
    clientId && clientSecret
      ? [
          Google({
            clientId,
            clientSecret,
            authorization: {
              params: {
                scope: "openid email profile",
                prompt: "select_account"
              }
            },
            profile({ sub, email, given_name }) {
              return { id: sub, email, name: given_name?.trim() || null }
            }
          })
        ]
      : [],
  session: { strategy: "jwt" },
  callbacks: {
    signIn({ account, profile }) {
      return (
        account?.provider === "google" &&
        !!profile &&
        "email_verified" in profile &&
        profile.email_verified === true &&
        isAllowed(profile.email)
      )
    },
    jwt({ token }) {
      // The encrypted cookie keeps only the verified address and given name.
      return { email: token.email, name: token.name }
    },
    session({ session, token }) {
      // Recheck existing sessions after a list change. /api/auth/session is public.
      return { expires: session.expires, allowed: isAllowed(token.email) }
    },
    redirect({ url, baseUrl }) {
      const welcome = `${baseUrl}/?welcome=1`
      return url === "/?welcome=1" || url === welcome ? welcome : baseUrl
    }
  }
} satisfies NextAuthOptions

export const signInEnabled =
  !!secret && options.providers.length > 0 && allowedEmails.size > 0

export const handler = signInEnabled
  ? NextAuth(options)
  : () => new Response(null, { status: 503 })

export async function getLabVisitor() {
  if (!signInEnabled) return null
  // NextAuth can generate a CSRF token even on reads. Skip runtime prerendering.
  await io()
  return getServerSession({
    ...options,
    callbacks: {
      ...options.callbacks,
      // Only the server-side read needs a name. Keep it off /api/auth/session.
      session({ token }) {
        return isAllowed(token.email) ? { firstName: token.name } : null
      }
    }
  })
}

export async function hasLabAccess() {
  return (await getLabVisitor()) !== null
}
