import { Suspense } from "react"
import { getLabVisitor, signInEnabled } from "@/auth"
import { Lab } from "@/components/Lab"
import { LoadingBar } from "@/components/LoadingBar"
import { Still } from "@/components/Still"
import styles from "@/components/Lab.module.css"

export default function Home({ searchParams }: PageProps<"/">) {
  return (
    <main className={styles.lab}>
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
  return (
    <Lab
      showSignIn={showSignIn}
      signInFailed={showSignIn && !!error}
      signedIn={visitor}
      justSignedIn={!!visitor && welcome === "1"}
    />
  )
}
