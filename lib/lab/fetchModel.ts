export const LAB_MODEL = "/models/lab.glb"
export const COLLISION_MODEL = "/models/lab-collision.glb"

declare global {
  interface Window {
    modelRequests?: Record<string, XMLHttpRequest | undefined>
  }
}

/**
 * Inlined in the static page, so the downloads don't wait for the session read that React waits for.
 * Not `<link rel="preload">`: Safari ignores it for fetch and downloads everything twice.
 */
export const startModelRequests = `
if (window.WebGL2RenderingContext) {
  window.modelRequests = {}
  for (const url of ${JSON.stringify([LAB_MODEL, COLLISION_MODEL])}) {
    const request = (modelRequests[url] = new XMLHttpRequest())
    request.open("GET", url)
    request.responseType = "arraybuffer"
    request.send()
  }
}`

/** Picks up the request the page started, or makes one if it has already been used. */
export function fetchModel(url: string, onProgress?: (bytes: number) => void) {
  let request = window.modelRequests?.[url]
  if (request) delete window.modelRequests![url]
  else {
    request = new XMLHttpRequest()
    request.open("GET", url)
    request.responseType = "arraybuffer"
    request.send()
  }
  return new Promise<ArrayBuffer>((resolve, reject) => {
    const finish = () => {
      if (request.status === 200) resolve(request.response)
      else reject(new Error(`Could not load ${url} (${request.status})`))
    }
    if (request.readyState === XMLHttpRequest.DONE) return finish()
    request.onprogress = (event) => onProgress?.(event.loaded)
    request.onloadend = finish
  })
}
