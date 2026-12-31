import type { Metadata, Viewport } from "next"
import "./globals.css"

export const metadata: Metadata = {
  title: "labs"
}

export const viewport: Viewport = {
  themeColor: "#08090f",
  viewportFit: "cover", // draw behind the notch
  minimumScale: 1 // do not zoom out to fit what runs past the window, see below
}

/**
 * On an upright iPhone, Safari puts the status bar above the page and its controls below; on the outer display of an
 * iPhone Duo, beside and below. It draws the page there too, but only what runs past the window, and does not say how
 * far that is; so measure it against the screen.
 * What runs past the top or left is reached by keeping the page scrolled by that much.
 * Inline, so the first paint already has the right size. See `.lab` and `.view` in Lab.module.css.
 */
const measureHiddenEdges = `
if (/iPhone/.test(navigator.userAgent)) {
  // before 26, Safari's bars were opaque; other browsers have their own bars, and don't say "Version"
  const seeThrough = /Version\\/(\\d+)/.exec(navigator.userAgent)?.[1] >= 26
  let x = 0
  let y = 0
  const hold = () => {
    if (scrollX !== x || scrollY !== y) scrollTo(x, y)
  }
  // how much of what is hidden is above the page; goes by how tall the page would be with Safari's controls shrunk
  const statusBar = (screenHeight, hidden) => {
    const probe = document.body.appendChild(document.createElement("div"))
    probe.style.cssText = "position: absolute; height: 100lvh"
    const tallest = probe.offsetHeight
    probe.remove()
    // with the address bar at the top, that is the whole screen, and the controls below are 92px high;
    // otherwise it leaves out the status bar and 58px of controls
    return tallest === screenHeight ? hidden - 92 : screenHeight - tallest - 58
  }
  const measure = () => {
    const { clientWidth: width, style } = document.documentElement
    const [short, long] = [screen.width, screen.height].sort((a, b) => a - b)
    const sideways = width > innerHeight
    const beside = (sideways ? long : short) - width
    const hidden = Math.max(0, (sideways ? short : long) - innerHeight)
    const closed = short < 600 && beside >= 40 && beside <= 200
    // the controls stay next to the camera, which is at the top right when upright
    const left = closed && sideways && (screen.orientation?.angle ?? window.orientation) === 90
    const upright = seeThrough && short < 600 && !sideways && beside === 0
    x = left ? beside : 0
    y = upright ? Math.min(hidden, Math.max(0, statusBar(long, hidden))) : 0
    style.setProperty("--left", x + "px")
    style.setProperty("--right", (closed && !left ? beside : 0) + "px")
    style.setProperty("--below", (closed ? hidden : upright ? hidden - y : 0) + "px")
    style.setProperty("--above", y + "px")
    hold()
  }
  const turned = () => {
    measure()
    setTimeout(measure, 500) // Safari may move the page once it has finished turning
  }
  history.scrollRestoration = "manual"
  measure()
  addEventListener("scroll", hold, { passive: true })
  for (const event of ["resize", "pageshow", "load"]) addEventListener(event, measure)
  // turning it upside down does not resize the window
  addEventListener("orientationchange", turned)
  screen.orientation?.addEventListener("change", turned)
}`

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body>
        <script dangerouslySetInnerHTML={{ __html: measureHiddenEdges }} />
        {children}
      </body>
    </html>
  )
}
