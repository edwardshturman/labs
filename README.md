![The CS labs at USFCA, rendered in ASCII](app/opengraph-image.png)

# the labs

the cs labs is the student-curated common room for computer science at usfca. friends & faculty can drop by to study together, share a space, a cup of tea, and some laughs.

this project is a companion web app for the space, modelled as a digital recreation of it via lidar scan + three.js.

## usage

### navigation & movement

use <kbd>WASD</kbd> and mouse to look around on desktop. on touchscreens, steer with the joystick and drag.

devices with reduced motion enabled have breathing & head bob disabled.

### interactive objects

hover over a glowing object or center it in your view while walking to see its action. click, tap, or press space or enter on either speaker to open the spotify playlist in a new tab.

turn left from the entrance and look for `[ tap one card ]` on the printer. click, tap, or press space or enter to sign in with google in the same tab. you'll return to the labs. the printer stops glowing when you're signed in with an allowed account.

## roadmap

- higher-quality scans
- more interactive objects:
  - clicking the guitar plays a tune
  - clicking the whiteboard opens up a collaborative shopping list / drawing board
- rescan workflow + automatically realign the layout, repairs, and interactive objects

## running locally

use node 24 & bun (tested on 1.4.2). run `bun install --frozen-lockfile`, then `bun dev` to walk around and tune the camera & ascii filter. for production, run `bun run build && bun start`.

to enable the speakers, set `NEXT_PUBLIC_SPOTIFY_PLAYLIST_URL` to the full spotify playlist url in `.env.local` or your deployment's build environment. next.js includes the url in the public client bundle at build time. leave it unset to keep the speakers inactive.

### google sign-in

create a google oauth web client. register `http://localhost:3000/api/auth/callback/google` and the same path on your production https origin as authorized redirect uris. set these server-only variables in `.env.local` and in your deployment environment.

```dotenv
NEXTAUTH_URL=http://localhost:3000
NEXTAUTH_SECRET=
GOOGLE_CLIENT_ID=
GOOGLE_CLIENT_SECRET=
AUTH_ALLOWED_EMAILS=alice@example.com,bob@example.com
```

use the site's origin for `NEXTAUTH_URL`. generate a separate `NEXTAUTH_SECRET` for each environment with `openssl rand -base64 32`. keep all five variables private to the server, without a `NEXT_PUBLIC_` prefix.

the room is public. sign-in stays off without both google credentials, a session secret and a nonempty list. nextauth checks the verified google email against exact, case-insensitive addresses and stores the address and given name in an encrypted http-only session cookie. the given name is used for a brief welcome after sign-in. no database is needed. restart or redeploy after editing the list. existing sessions are checked against the current list on each read.

use `await getLabVisitor()` from `@/auth` inside any future protected server action or route handler, and refuse access when it returns `null`. the printer's glow is only a visual cue.

## a note on assets

a fresh clone includes everything the app serves. git tracks the compressed scene & collision mesh in `public/models/`, the desktop & touch fallback frames in `config/still.json`, and the share image above.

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
- `separate_printer` in `scripts/assemble.py` selects the printer from the original room scan. check its bounds after a rescan.
