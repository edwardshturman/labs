"use client"

import { useEffect, useRef, useState } from "react"
import styles from "./Lab.module.css"

const BAR = 24

export function Lab() {
  const canvas = useRef<HTMLCanvasElement>(null)
  const enter = useRef<() => void>(null)
  const [walking, setWalking] = useState(false)
  const [progress, setProgress] = useState(0)
  const [state, setState] = useState<"loading" | "ready" | "failed">("loading")

  useEffect(() => {
    const abort = new AbortController()
    let stop: (() => void) | undefined
    const report = (fraction: number) => {
      if (!abort.signal.aborted) setProgress(fraction)
    }
    import("@/lib/lab/start")
      .then(({ startLab }) => startLab(canvas.current!, report, abort.signal))
      .then((lab) => {
        if (abort.signal.aborted) return lab.stop()
        stop = lab.stop
        enter.current = lab.enter
        setState("ready")
      })
      .catch((error) => {
        if (abort.signal.aborted) return
        console.error(error)
        setState("failed")
      })
    document.addEventListener(
      "pointerlockchange",
      () => setWalking(document.pointerLockElement === canvas.current),
      abort
    )
    return () => {
      abort.abort()
      stop?.()
    }
  }, [])

  const filled = Math.round(progress * BAR)
  return (
    <main className={styles.lab}>
      <canvas
        ref={canvas}
        className={styles.canvas}
        role="img"
        aria-label="A 3D model of a computer science lab, drawn in ASCII characters"
      />
      {state !== "ready" && (
        <pre className={styles.status} role="status">
          {state === "failed"
            ? "could not load the lab"
            : `[${"#".repeat(filled)}${".".repeat(BAR - filled)}]`}
        </pre>
      )}
      {state === "ready" &&
        (walking ? (
          <p className={`${styles.hint} ${styles.keys}`}>
            WASD to walk, mouse to look, Esc to stop
          </p>
        ) : (
          <button className={styles.hint} onClick={() => enter.current?.()}>
            [ click to walk ]
          </button>
        ))}
    </main>
  )
}
