import GUI from "lil-gui"
import cameraConfig from "@/config/camera.json"
import type { AsciiParams } from "./ascii/params"
import type { Still } from "./captureStill"

// A still stretches to the window, so its cells match the live ones exactly in a window this tall.
// The aspects reach the sides of ultrawide screens, and of phones on their side.
const STILLS = {
  desktop: { height: 1000, aspect: 3 },
  touch: { height: 720, aspect: 2.2 }
}

interface Tools {
  visitor: { at: { x: number; z: number }; headingDeg: number }
  setFilter(on: boolean): void
  captureStill(cols: number, rows: number): Still
}

/** Development only: `__DEV_PANEL__` keeps this out of production builds. */
export function openDebugPanel(
  params: AsciiParams,
  apply: () => void,
  { visitor, setFilter, captureStill }: Tools
) {
  const gui = new GUI({ title: "ascii" })
  gui.onChange(apply)
  if (matchMedia("(pointer: coarse)").matches) gui.close()

  // the F key works while walking too, when the pointer is locked and cannot reach the panel
  const view = {
    filter: true,
    get spot() {
      return `x ${visitor.at.x.toFixed(1)}, z ${visitor.at.z.toFixed(1)}, facing ${visitor.headingDeg}°`
    }
  }
  const filter = gui
    .add(view, "filter")
    .name("ascii filter (F)")
    .onChange(setFilter)
  const spot = gui.add(view, "spot").name("you are at").listen()
  spot.domElement.querySelector("input")!.readOnly = true
  const onKey = (e: KeyboardEvent) => {
    const typing =
      e.target instanceof HTMLInputElement &&
      e.target.type === "text" &&
      !e.target.readOnly
    if (e.code === "KeyF" && !e.repeat && !e.metaKey && !e.ctrlKey && !typing)
      filter.setValue(!view.filter)
  }
  addEventListener("keydown", onKey)
  gui.add(params, "ramp")
  gui.add(params, "cellSize", 5, 24, 1)
  gui.add(params, "cellSizeMobile", 5, 24, 1)

  const color = gui.addFolder("color")
  color.add(params, "colorMode", ["sampled", "mono"])
  color.addColor(params, "foreground")
  color.addColor(params, "background")
  color.add(params, "saturation", 0, 3, 0.05)
  color.add(params, "glyphBrightness", 0, 1, 0.01)
  color.add(params, "fill", 0, 1, 0.01)

  const tone = gui.addFolder("tone")
  tone.add(params, "black", 0, 1, 0.01)
  tone.add(params, "white", 0, 1.5, 0.01)
  tone.add(params, "contrast", 0.2, 3, 0.05)
  tone.add(params, "gamma", 0.2, 3, 0.05)
  tone.add(params, "unlit")

  const edges = gui.addFolder("edges")
  edges.add(params, "edges")
  edges.add(params, "depthEdge", 0.005, 0.3, 0.005)
  edges.add(params, "colorEdge", 0.02, 1, 0.01)
  edges.add(params, "edgeBoost", 0.5, 3, 0.05)
  edges.add(params, "objectGlow", 0, 1, 0.01)

  // read by the visitor and the hallway fade every frame
  const { stride, bob, breathing, hallway } = cameraConfig
  const body = gui.addFolder("body")
  body.add(cameraConfig, "eyeHeight", 1.2, 1.8, 0.01).name("eye height (m)")
  body.add(bob, "rise", 0, 0.12, 0.005).name("bob up (m)")
  body.add(bob, "sway", 0, 0.08, 0.002).name("bob sideways (m)")
  body.add(bob, "stepLength", 0.4, 1.5, 0.05).name("step length (m)")
  body.add(stride, "sideways", 0.4, 1, 0.05).name("sideways step (×)")
  body.add(stride, "backward", 0.4, 1, 0.05).name("backward step (×)")
  body.add(breathing, "periodSeconds", 2, 20, 0.5).name("breath duration (s)")
  body.add(breathing, "forward", 0, 0.1, 0.005).name("breath forward (m)")
  body.add(breathing, "rise", 0, 0.05, 0.002).name("breath up (m)")
  const hall = gui.addFolder("hallway: how far you see in")
  hall.add(hallway, "nearReach", 0.1, 4.5, 0.1).name("at the door (m)")
  hall.add(hallway, "farReach", 0.1, 4.5, 0.1).name("across the room (m)")

  const actions = {
    ascii: () => download("ascii.json", params),
    camera: () => download("camera.json", cameraConfig),
    still() {
      const capture = (
        { height, aspect }: { height: number; aspect: number },
        cellSize: number
      ) => {
        const rows = Math.round(height / cellSize)
        return captureStill(Math.round((rows * aspect) / 0.6), rows)
      }
      download("still.json", {
        desktop: capture(STILLS.desktop, params.cellSize),
        touch: capture(STILLS.touch, params.cellSizeMobile)
      })
    }
  }
  gui.add(actions, "ascii").name("export ascii.json")
  gui.add(actions, "camera").name("export camera.json")
  gui.add(actions, "still").name("export still.json")
  return {
    show: (on: boolean) => gui.show(on),
    close() {
      removeEventListener("keydown", onKey)
      gui.destroy()
    }
  }
}

function download(name: string, data: object) {
  const url = URL.createObjectURL(
    new Blob([JSON.stringify(data, null, 2) + "\n"], {
      type: "application/json"
    })
  )
  Object.assign(document.createElement("a"), {
    href: url,
    download: name
  }).click()
  URL.revokeObjectURL(url)
}
