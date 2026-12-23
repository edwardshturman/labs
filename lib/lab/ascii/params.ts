import config from "@/config/ascii.json"

export type AsciiParams = Omit<typeof config, "colorMode"> & {
  colorMode: "sampled" | "mono"
}

export const defaultParams = (): AsciiParams => ({ ...config }) as AsciiParams
