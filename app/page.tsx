import { Suspense } from "react"
import { getLabVisitor, signInEnabled } from "@/auth"
import { Lab } from "@/components/Lab"
import { LoadingBar } from "@/components/LoadingBar"
import { Still } from "@/components/Still"
import styles from "@/components/Lab.module.css"

/**
 * Coming back from sign-in starts at the printer, so the still, which shows the view from the door, stays hidden.
 * Inline, so it runs before the first paint. See `.still` in Lab.module.css.
 */
const markSignIn = `
try {
  if (sessionStorage.getItem("signing-in") !== null)
    document.documentElement.dataset.signingIn = ""
} catch {} // the browser blocks storage
`

export default function Home({ searchParams }: PageProps<"/">) {
  return (
    <main className={styles.lab}>
      <script dangerouslySetInnerHTML={{ __html: markSignIn }} />
      <div className={`${styles.view} ${styles.still}`} aria-hidden>
        <Still />
      </div>
      <Suspense fallback={<LoadingBar />}>
        <LabWithSession searchParams={searchParams} />
      </Suspense>
    </main>
  )
}

async function LabWithSession({
  searchParams
}: Pick<PageProps<"/">, "searchParams">) {
  const [visitor, { error }] = await Promise.all([
    getLabVisitor(),
    searchParams
  ])
  const showSignIn = signInEnabled && !visitor
  return (
    <Lab
      showSignIn={showSignIn}
      signInFailed={showSignIn && !!error}
      signedIn={
        visitor && { firstName: visitor.firstName, avatar: visitor.avatar }
      }
    />
  )
}
