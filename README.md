![The CS labs at USFCA, rendered in ASCII](app/opengraph-image.png)

# the labs

the cs labs is the student-curated common room for computer science at usfca. friends & faculty can drop by to study together, share a space, a cup of tea, and some laughs.

this project is a companion web app for the space, modelled as a digital recreation of it via lidar scan + three.js.

## usage

### navigation & movement

on desktop, click in, then use <kbd>WASD</kbd> to walk and the mouse to look around. press <kbd>Esc</kbd> to stop. on touchscreens, steer with the joystick and drag.

devices with reduced motion enabled have breathing & head bob disabled.

### interactive objects

hover over or look at a glowing object to see its action. you can click, tap, or press <kbd>Space</kbd> or <kbd>Enter</kbd> on an object to interact with it in the way its tooltip suggests.

interacting with the printer will ask you to sign in with google, after which you'll return to the labs. depending on what account you sign in with, this may unlock certain features & easter eggs :)

everyone sees the same live whiteboard. signed-in, approved visitors can click it to be able to pick up a marker and draw. hover over a stroke to see who drew it. press <kbd>Esc</kbd>, or tap done, to walk away.

## roadmap

- higher-quality scans
- more interactive objects:
  - clicking the guitar plays a tune
- rescan workflow + automatically realign the layout, repairs, and interactive objects

## running locally

use node 24 & bun (tested on 1.4.2). run `bun install --frozen-lockfile`, then `bun dev` to walk around and tune the camera & ascii filter. for production, run `bun run build && bun start`.

to enable the speakers, set `NEXT_PUBLIC_SPOTIFY_PLAYLIST_URL` to the full spotify playlist url in `.env.local` or your deployment's build environment. next.js includes the url in the public client bundle at build time. leave it unset to keep the speakers inactive.

### auth

to enable google sign-in via the printer:

create a google oauth web client. register `http://localhost:3000/api/auth/callback/google` and the same path on your production https origin as authorized redirect uris. set these server-only variables in `.env.local` and in your deployment environment:

```dotenv
NEXTAUTH_URL=http://localhost:3000
NEXTAUTH_SECRET=
GOOGLE_CLIENT_ID=
GOOGLE_CLIENT_SECRET=
AUTH_ALLOWED_EMAILS=example1@usfca.edu,example2@usfca.edu
```

use the site's origin for `NEXTAUTH_URL`. generate a separate `NEXTAUTH_SECRET` for each environment with `openssl rand -base64 32`. keep all five variables private to the server, without a `NEXT_PUBLIC_` prefix. no database needed.

use `await getLabVisitor()` from `@/auth` inside any future protected server action or route handler, and refuse access when it returns `null`. the printer's glow is only a visual cue.

### whiteboard

the drawing lives in a cloudflare worker with a durable object, the code for which is in `whiteboard/`. to run it locally, you'll need [auth](#auth) set up as described above, as it's gated to `AUTH_ALLOWED_EMAILS`.

make up a secret with `openssl rand -base64 32` and put it in `whiteboard/.dev.vars`:

```dotenv
WHITEBOARD_SECRET=
```

add the same secret to the site's `.env.local`, along with the worker's address. you can also leave these unset to keep the whiteboard inactive.

```dotenv
WHITEBOARD_SECRET=
NEXT_PUBLIC_WHITEBOARD_URL=http://localhost:8787
```

then run `bun dev` in both the repo root and `whiteboard/`.

to deploy it, put a different secret in `whiteboard/.dev.vars.production`. in `whiteboard/`, run `bun install`, `bunx cf auth login`, and `bun run deploy --secrets-file .dev.vars.production`. set both variables above in the site's deployment environment, with the worker's `https://` address, and redeploy the site.

the worker stores the drawing, plus the artist's first name for the tooltip on hover, as well as a unique code to dedupe names, seeded by their email address & the secret.

## a note on assets

a fresh clone includes everything the app serves. git tracks the compressed scene & collision mesh in `public/models/`, a few extras for signed-in visitors in `models/`, the desktop & touch fallback frames in `config/still.json`, and the share image above.

git ignores `assets/` because the originals are large and the intermediate files can be regenerated. rebuilding the scene from scratch requires the four original files marked below.

```text
assets/
├── raw/
│   ├── lab.glb                 # required · full lidar scan of the labs
│   └── objects/                # optional close-up scans for checking dimensions
├── objects/
│   ├── guitar/front.jpg        # required · guitar & fretboard
│   ├── od11/top.jpg            # required · grille for both speakers
│   └── whiteboard/front.jpg    # required · whiteboard surface
├── refs/                       # screenshots of the desired ascii style
├── review/
│   ├── topdown.png             # generated floor plan
│   ├── topdown.json            # pixel-to-meter mapping
│   ├── topdown-marked.png      # optional spawn, direction, and barrier annotations
│   └── confirm-*.png           # placement checks
└── source/
    ├── room.glb                # leveled & centered scan
    ├── repair/                 # textures for patched surfaces
    ├── room-repaired.glb       # rebuilt floor, tables, and ceiling patches
    ├── room-cut.glb            # scanned objects removed
    ├── standins/               # replacement models, textures, and texture coordinates
    ├── alignment.json          # object positions & rotations
    ├── extras.glb              # easter eggs
    ├── lab.glb                 # assembled scene before compression
    └── lab-collision.glb       # simplified mesh for walking
```

## rebuilding the scene

place the original scan & three photos in the paths above. filenames are case-insensitive. install blender 5.3, python 3 (numpy, scipy, and pillow), and google chrome in addition to the app dependencies. set `BLENDER` to the executable if it's outside the default macos location.

run `./build.sh` from the repo root to rebuild the scene & collision mesh, compress both, and refresh the fallback frames & share image. use this after changing repairs in `scripts/room.config.json` or object placements in `scripts/placements.json`.

if you only changed the spawn, camera, or ascii settings, run `./build.sh preview` to refresh the frames & share image. this uses chrome and the checked-in models, so you don't need blender or the original files.

config files you can tweak:

- `config/layout.json` sets the spawn, facing direction, and barriers for the app & blender
- `config/camera.json` sets eye height & pitch for the app and blender's spawn view
- `config/ascii.json` controls the filter
- `config/objects.json` sets which objects glow and what their tooltips say. tune the intensity with `objectGlow` in `config/ascii.json`
