import type { CSSProperties } from "react"
import stills from "@/config/still.json"
import styles from "./Still.module.css"

/**
 * The view from the door as plain text, so it shows before any script or model has loaded.
 * Made with "export still.json" in the development panel.
 */
export function Still() {
  return (
    <>
      <Frame still={stills.desktop} className={styles.desktop} />
      <Frame still={stills.touch} className={styles.touch} />
    </>
  )
}

function Frame({
  still,
  className
}: {
  still: typeof stills.desktop
  className: string
}) {
  return (
    <div
      className={`${styles.still} ${className}`}
      style={
        {
          "--cols": still.cols,
          "--rows": still.rows,
          backgroundImage: `url(${still.fill})`
        } as CSSProperties
      }
    >
      <pre
        className={styles.text}
        style={{ backgroundImage: `url(${still.ink})` }}
      >
        {still.text}
      </pre>
    </div>
  )
}
