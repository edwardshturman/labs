import { useSyncExternalStore } from "react"
import type { Tool } from "@/lib/whiteboard/protocol"
import type { Board } from "@/lib/whiteboard/board"
import styles from "./Lab.module.css"

/** What to do at the whiteboard. */
export function DrawingHint({
  board,
  tool
}: {
  board: Board
  tool: Tool | null
}) {
  const status = useSyncExternalStore(
    board.subscribe,
    () => board.status,
    () => "connecting" as const
  )
  const hint = {
    watching: "can't draw right now, try refreshing",
    connecting: "connecting…",
    drawing: !tool
      ? "pick a marker to draw"
      : tool === "eraser"
        ? tool
        : `${tool} marker`,
    full: tool === "eraser" ? tool : "the board is full, erase something first"
  }[status]
  return (
    <p className={`${styles.hint} ${styles.drawing}`} role="status">
      {hint}
      <span className={styles.click}>, Esc to stop</span>
    </p>
  )
}
