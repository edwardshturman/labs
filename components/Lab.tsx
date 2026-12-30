"use client"

import { useEffect, useRef, useState } from "react"
import type { Drawing } from "@/lib/lab/drawing"
import type { SignedInVisitor } from "@/lib/lab/printerScreen"
import type { Walking } from "@/lib/lab/visitor"
import type { Board } from "@/lib/whiteboard/board"
import { DrawingHint } from "./DrawingHint"
import styles from "./Lab.module.css"
import { LoadingBar } from "./LoadingBar"

const whiteboardUrl = process.env.NEXT_PUBLIC_WHITEBOARD_URL?.trim()

/** Signing in leaves the page. The tab remembers, to start back at the printer however it went. */
const signingIn = {
  get started() {
    try {
      return sessionStorage.getItem("signing-in") !== null
    } catch {
      return false // the browser blocks storage
    }
  },
  set started(started) {
    try {
      if (started) sessionStorage.setItem("signing-in", "")
      else sessionStorage.removeItem("signing-in")
    } catch {}
  }
}

export function Lab({
  showSignIn,
  signInFailed,
  signedIn
}: {
  showSignIn: boolean
  signInFailed: boolean
  signedIn: SignedInVisitor | null
}) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const stick = useRef<HTMLDivElement>(null)
  const tooltip = useRef<HTMLOutputElement>(null)
  const lab = useRef<{
    enter(): void
    leave(): void
    stopDrawing(): void
  }>(null)
  const [walking, setWalking] = useState<Walking>(null)
  const [progress, setProgress] = useState(0)
  const [state, setState] = useState<"loading" | "live" | "still">("loading")
  const [failed, setFailed] = useState(signInFailed)
  const [board, setBoard] = useState<Board | null>(null)
  const [drawing, setDrawing] = useState<Drawing | null>(null) // while at the whiteboard

  // Drop the sign-in error from the URL so a refresh doesn't repeat it.
  useEffect(() => {
    if (signInFailed) window.history.replaceState(null, "", "/")
  }, [signInFailed])

  useEffect(() => {
    const abort = new AbortController()
    const { signal } = abort
    let stop: (() => void) | undefined
    let joined: Board | undefined
    let busy = false
    async function signInWithGoogle() {
      if (busy) return
      busy = true
      lab.current?.leave()
      setFailed(false)
      try {
        const { signIn } = await import("next-auth/react")
        if (signal.aborted) return
        signingIn.started = true
        await signIn("google")
      } catch {
        signingIn.started = false
        setFailed(true)
      } finally {
        busy = false
      }
    }
    Promise.all([
      import("@/lib/lab/start"),
      whiteboardUrl ? import("@/lib/whiteboard/board") : undefined
    ])
      .then(([{ startLab }, whiteboard]) => {
        signal.throwIfAborted()
        joined = whiteboard?.joinBoard(whiteboardUrl!, !!signedIn)
        setBoard(joined ?? null)
        return startLab(canvas.current!, {
          signal,
          stick: stick.current!,
          tooltip: tooltip.current!,
          onSignIn: showSignIn ? signInWithGoogle : undefined,
          board: joined,
          onDraw: setDrawing,
          signedIn: signedIn ?? undefined,
          fromSignIn: signingIn.started,
          onWalk: setWalking,
          onProgress(fraction) {
            if (!signal.aborted) setProgress(fraction)
          },
          onInterrupt(interrupted) {
            if (!signal.aborted) setState(interrupted ? "still" : "live")
          }
        })
      })
      .then((started) => {
        if (signal.aborted) return started.stop()
        signingIn.started = false
        stop = started.stop
        lab.current = started
        setState("live")
      })
      .catch((error) => {
        if (signal.aborted) return
        // no WebGL2, or the model did not arrive: the still is the page
        console.warn(error)
        setState("still")
        setBoard(null)
        joined?.leave()
        joined = undefined
      })
    return () => {
      abort.abort()
      stop?.()
      setDrawing(null)
      setBoard(null)
      joined?.leave()
    }
  }, [showSignIn, signedIn])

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
          aria-label={`A 3D model of a computer science lab, drawn in ASCII characters${signedIn ? `. The printer's screen shows you signed in${signedIn.firstName ? ` as ${signedIn.firstName}` : ""}` : ""}`}
        />
      </div>
      <output ref={tooltip} className={styles.tooltip} />
      {failed && (
        <p
          className={`${styles.hint} ${styles.keys} ${styles.notice}`}
          role="status"
        >
          sign-in failed
        </p>
      )}
      {state === "loading" && <LoadingBar progress={progress} />}
      <div ref={stick} className={styles.stick} aria-hidden>
        <span className={styles.knob}>@</span>
      </div>
      {state === "live" && board && drawing && (
        <>
          <DrawingHint board={board} tool={drawing.tool} />
          <button
            className={`${styles.hint} ${styles.leave} ${styles.tap}`}
            onClick={() => lab.current?.stopDrawing()}
          >
            [ done ]
          </button>
        </>
      )}
      {state === "live" && !walking && !drawing && (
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
