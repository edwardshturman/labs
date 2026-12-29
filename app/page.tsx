import { Suspense } from "react"
import { getLabVisitor, signInEnabled } from "@/auth"
import { Lab } from "@/components/Lab"
import { LoadingBar } from "@/components/LoadingBar"
import { Still } from "@/components/Still"
import styles from "@/components/Lab.module.css"
import { startModelRequests } from "@/lib/lab/fetchModel"

export default function Home({ searchParams }: PageProps<"/">) {
  return (
    <main className={styles.lab}>
      <script dangerouslySetInnerHTML={{ __html: startModelRequests }} />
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
  const [visitor, { error, welcome }] = await Promise.all([
    getLabVisitor(),
    searchParams
  ])
  const showSignIn = signInEnabled && !visitor
  let notice: string | null = null
  if (visitor && welcome === "1")
    notice = visitor.firstName
      ? `[ welcome ${visitor.firstName.toLowerCase()} ]`
      : "[ welcome ]"
  else if (showSignIn && error)
    // NextAuth's code for an account that isn't verified and allowlisted.
    notice =
      error === "AccessDenied"
        ? "sign-in failed. try another google account"
        : "sign-in failed"
  return <Lab showSignIn={showSignIn} initialNotice={notice} />
}
