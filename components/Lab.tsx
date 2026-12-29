"use client"

import { useEffect, useRef, useState } from "react"
import type { Walking } from "@/lib/lab/visitor"
import styles from "./Lab.module.css"

const BAR = 24

export function Lab({
  showSignIn,
  signInFailed,
  greeting
}: {
  showSignIn: boolean
  signInFailed: boolean
  greeting: string | null
}) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const stick = useRef<HTMLDivElement>(null)
  const tooltip = useRef<HTMLOutputElement>(null)
  const lab = useRef<{ enter(): void; leave(): void }>(null)
  const [walking, setWalking] = useState<Walking>(null)
  const [progress, setProgress] = useState(0)
  const [state, setState] = useState<"loading" | "live" | "still">("loading")
  const [failed, setFailed] = useState(signInFailed)
  const notice =
    failed && showSignIn
      ? "sign-in failed. try another google account"
      : greeting

  useEffect(() => {
    if (greeting) window.history.replaceState(null, "", "/")
  }, [greeting])

  useEffect(() => {
    const abort = new AbortController()
    const { signal } = abort
    let stop: (() => void) | undefined
    let signingIn = false
    async function signInWithGoogle() {
      if (signingIn) return
      signingIn = true
      lab.current?.leave()
      setFailed(false)
      try {
        const { signIn } = await import("next-auth/react")
        if (signal.aborted) return
        await signIn("google", { callbackUrl: "/?welcome=1" })
      } catch {
        setFailed(true)
      } finally {
        signingIn = false
      }
    }
    import("@/lib/lab/start")
      .then(({ startLab }) =>
        startLab(canvas.current!, {
          signal,
          stick: stick.current!,
          tooltip: tooltip.current!,
          onSignIn: showSignIn ? signInWithGoogle : undefined,
          onWalk: setWalking,
          onProgress(fraction) {
            if (!signal.aborted) setProgress(fraction)
          },
          onInterrupt(interrupted) {
            if (!signal.aborted) setState(interrupted ? "still" : "live")
          }
        })
      )
      .then((started) => {
        if (signal.aborted) return started.stop()
        stop = started.stop
        lab.current = started
        setState("live")
      })
      .catch((error) => {
        if (signal.aborted) return
        // no WebGL2, or the model did not arrive: the still is the page
        console.warn(error)
        setState("still")
      })
    return () => {
      abort.abort()
      stop?.()
    }
  }, [showSignIn])

  const filled = Math.round(progress * BAR)
  return (
    <div
      className={styles.live}
      data-state={state}
      data-walking={walking ?? undefined}
    >
      <div className={styles.view}>
        <canvas
          ref={canvas}
          className={styles.canvas}
          role="img"
          aria-label="A 3D model of a computer science lab, drawn in ASCII characters"
        />
      </div>
      <output ref={tooltip} className={styles.tooltip} />
      {notice && (
        <p
          className={`${styles.hint} ${styles.keys} ${styles.notice}`}
          role="status"
        >
          {notice}
        </p>
      )}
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
      <div ref={stick} className={styles.stick} aria-hidden>
        <span className={styles.knob}>@</span>
      </div>
      {state === "live" && !walking && (
        <button className={styles.hint} onClick={() => lab.current?.enter()}>
          [ <span className={styles.click}>click</span>
          <span className={styles.tap}>tap</span> to walk ]
        </button>
      )}
      {state === "live" && walking === "mouse" && (
        <p className={`${styles.hint} ${styles.keys}`}>
          WASD to walk, mouse to look, Esc to stop
        </p>
      )}
      {state === "live" && walking === "touch" && (
        <>
          <p className={`${styles.hint} ${styles.keys} ${styles.thumbs}`}>
            left thumb walks, right looks
          </p>
          <button
            className={`${styles.hint} ${styles.leave}`}
            onClick={() => lab.current?.leave()}
          >
            [ stop ]
          </button>
        </>
      )}
    </div>
  )
}
