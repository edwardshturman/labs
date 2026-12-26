import { MathUtils } from "three"

const REACH = 48 // px from the middle of the stick to full speed
const DEAD = 0.15 // of the reach: a resting thumb does not creep
/** Radians per px of a finger looking around. */
export const LOOK = MathUtils.degToRad(0.3)

/**
 * Two thumbs: the first touch on the left half is a joystick, any other drag looks around.
 * `stick` is moved to wherever the thumb lands; its styles place it from the CSS variables set here.
 */
export function createTouchControls(
  canvas: HTMLCanvasElement,
  stick: HTMLElement,
  look: (dx: number, dy: number) => void,
  signal: AbortSignal
) {
  let active = false
  let thumb: { id: number; x: number; y: number } | null = null
  let gaze: { id: number; x: number; y: number } | null = null
  const move = { right: 0, forward: 0 }

  const release = () => {
    thumb = null
    move.right = move.forward = 0
    stick.removeAttribute("style")
  }
  const place = (names: [string, string], x: number, y: number) => {
    stick.style.setProperty(names[0], `${x}px`)
    stick.style.setProperty(names[1], `${y}px`)
  }

  canvas.addEventListener(
    "pointerdown",
    ({ pointerId: id, clientX, clientY }) => {
      if (!active) return
      const box = stick.parentElement!.getBoundingClientRect()
      const [x, y] = [clientX - box.left, clientY - box.top]
      if (!thumb && clientX < innerWidth / 2) {
        thumb = { id, x: clientX, y: clientY }
        place(["--x", "--y"], x, y)
      } else if (!gaze) gaze = { id, x: clientX, y: clientY }
      else return
      canvas.setPointerCapture(id)
    },
    { signal }
  )
  canvas.addEventListener(
    "pointermove",
    ({ pointerId: id, clientX, clientY }) => {
      if (id === thumb?.id) {
        const [dx, dy] = [clientX - thumb.x, clientY - thumb.y]
        const distance = Math.hypot(dx, dy) || 1
        const pushed = Math.min(1, distance / REACH)
        const [x, y] = [(dx / distance) * pushed, (dy / distance) * pushed]
        const speed = Math.max(0, pushed - DEAD) / (1 - DEAD) / pushed
        move.right = x * speed
        move.forward = -y * speed
        place(["--dx", "--dy"], x * REACH, y * REACH)
      } else if (id === gaze?.id) {
        look((gaze.x - clientX) * LOOK, (gaze.y - clientY) * LOOK)
        gaze.x = clientX
        gaze.y = clientY
      }
    },
    { signal }
  )
  for (const type of ["pointerup", "pointercancel"] as const)
    canvas.addEventListener(
      type,
      ({ pointerId: id }) => {
        if (id === thumb?.id) release()
        if (id === gaze?.id) gaze = null
      },
      { signal }
    )
  // touch-action alone does not stop every browser from pulling the page
  canvas.addEventListener(
    "touchmove",
    (e) => {
      if (e.cancelable) e.preventDefault()
    },
    { signal, passive: false }
  )

  return {
    /** How far the stick is pushed, 0 to 1. */
    move,
    set active(on: boolean) {
      active = on
      release()
      gaze = null
    }
  }
}
