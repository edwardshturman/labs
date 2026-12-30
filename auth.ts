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
            profile({ sub, email, given_name, picture }) {
              return {
                id: sub,
                email,
                name: given_name?.trim() || null,
                image: picture
              }
            }
          })
        ]
      : [],
  session: { strategy: "jwt" },
  callbacks: {
    signIn({ account, profile }) {
      const allowed =
        account?.provider === "google" &&
        !!profile &&
        "email_verified" in profile &&
        profile.email_verified === true &&
        isAllowed(profile.email)
      // Turn others away without an error. They return signed out, to a printer that still glows.
      return allowed || "/"
    },
    jwt({ token }) {
      // The encrypted cookie keeps only the verified address, given name and picture URL.
      return { email: token.email, name: token.name, picture: token.picture }
    },
    session({ session }) {
      // NextAuth would add the name and address here. The browser doesn't need them.
      return { expires: session.expires }
    },
    redirect({ baseUrl }) {
      return baseUrl
    }
  }
} satisfies NextAuthOptions

export const signInEnabled =
  !!secret && options.providers.length > 0 && allowedEmails.size > 0

export const handler = signInEnabled
  ? NextAuth(options)
  : () => new Response(null, { status: 503 })

/**
 * The signed-in visitor, or null. Rechecks the allowlist on every read.
 * The address is for the server only: leave it out of anything sent to the browser.
 */
export async function getLabVisitor() {
  if (!signInEnabled) return null
  // NextAuth can generate a CSRF token even on reads. Skip runtime prerendering.
  await io()
  return getServerSession({
    ...options,
    callbacks: {
      ...options.callbacks,
      session({ token }) {
        return isAllowed(token.email)
          ? {
              email: token.email!,
              firstName: token.name,
              avatar: token.picture
            }
          : null
      }
    }
  })
}
