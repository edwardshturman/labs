import { Suspense } from "react"
import { getLabVisitor, signInEnabled } from "@/auth"
import { Lab } from "@/components/Lab"
import { Still } from "@/components/Still"
import styles from "@/components/Lab.module.css"

export default function Home({ searchParams }: PageProps<"/">) {
  return (
    <main className={styles.lab}>
      <div className={`${styles.view} ${styles.still}`} aria-hidden>
        <Still />
      </div>
      <Suspense>
        <LiveLab searchParams={searchParams} />
      </Suspense>
    </main>
  )
}

async function LiveLab({ searchParams }: Pick<PageProps<"/">, "searchParams">) {
  const [visitor, { error, welcome }] = await Promise.all([
    getLabVisitor(),
    searchParams
  ])
  const greeting =
    visitor && welcome === "1" && !error
      ? visitor.firstName
        ? `[ welcome ${visitor.firstName.toLowerCase()} ]`
        : "[ welcome ]"
      : null
  return (
    <Lab
      showSignIn={signInEnabled && !visitor}
      signInFailed={!!error}
      greeting={greeting}
    />
  )
}
