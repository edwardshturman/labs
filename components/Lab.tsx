"use client"

import { useEffect, useRef, useState, type ReactNode } from "react"
import styles from "./Lab.module.css"

const BAR = 24

/** The live lab. `children` is a still of it, shown while it loads and whenever it cannot run. */
export function Lab({ children }: { children: ReactNode }) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const enter = useRef<() => void>(null)
  const [walking, setWalking] = useState(false)
  const [progress, setProgress] = useState(0)
  const [state, setState] = useState<"loading" | "live" | "still">("loading")

  useEffect(() => {
    const abort = new AbortController()
    const { signal } = abort
    let stop: (() => void) | undefined
    import("@/lib/lab/start")
      .then(({ startLab }) =>
        startLab(canvas.current!, {
          signal,
          onProgress(fraction) {
            if (!signal.aborted) setProgress(fraction)
          },
          onInterrupt(interrupted) {
            if (!signal.aborted) setState(interrupted ? "still" : "live")
          }
        })
      )
      .then((lab) => {
        if (signal.aborted) return lab.stop()
        stop = lab.stop
        enter.current = lab.enter
        setState("live")
      })
      .catch((error) => {
        if (signal.aborted) return
        // no WebGL2, or the model did not arrive: the still is the page
        console.warn(error)
        setState("still")
      })
    document.addEventListener(
      "pointerlockchange",
      () => setWalking(document.pointerLockElement === canvas.current),
      { signal }
    )
    return () => {
      abort.abort()
      stop?.()
    }
  }, [])

  const filled = Math.round(progress * BAR)
  return (
    <main className={styles.lab} data-state={state}>
      <div
        className={styles.view}
        role="img"
        aria-label="A 3D model of a computer science lab, drawn in ASCII characters"
      >
        <div className={styles.still}>{children}</div>
        <canvas ref={canvas} className={styles.canvas} />
      </div>
      {state === "loading" && (
        <p
          className={`${styles.hint} ${styles.bar}`}
          role="progressbar"
          aria-label="Loading the lab"
          aria-valuenow={Math.round(progress * 100)}
        >
          [{"#".repeat(filled)}
          {".".repeat(BAR - filled)}]
        </p>
      )}
      {state === "live" &&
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
