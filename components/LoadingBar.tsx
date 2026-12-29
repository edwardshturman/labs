import styles from "./Lab.module.css"

const LENGTH = 24

export function LoadingBar({ progress = 0 }: { progress?: number }) {
  const filled = Math.round(progress * LENGTH)
  return (
    <p
      className={`${styles.hint} ${styles.bar}`}
      role="progressbar"
      aria-label="Loading the lab"
      aria-valuenow={Math.round(progress * 100)}
    >
      [{"#".repeat(filled)}
      {".".repeat(LENGTH - filled)}]
    </p>
  )
}
