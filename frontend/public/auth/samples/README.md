# Auth background candidate samples

Preview candidates for the login/signup page background (replacing the plain
blue gradient). Open any video file below directly in a browser or media
player, or serve the app and visit `/auth/samples/<file>`.
Keep all samples here for comparison — only the wired winner
(`../aurora-iss.webm`, currently active) ships on the auth pages.

| File | What it is | Source / license |
| --- | --- | --- |
| `aurora-pixabay.mp4` (11.8 MB) | Real northern-lights timelapse over landscape, closest to the blue-night aurora example, calm and premium | Pixabay video 90877 by 6696758 — Pixabay Content License (free, incl. commercial): https://pixabay.com/videos/aurora-borealis-northern-lights-90877/ |
| `aurora-nasa-iss.webm` (5.8 MB) + `aurora-nasa-poster.jpg` | Real aurora seen from the International Space Station, green/red curtains over Earth at night — sci-fi + nature, very AverQel (teal brand). **Currently wired** (trimmed loop at `../aurora-iss.webm`) | NASA SVS 31281, Earth Science and Remote Sensing Unit, NASA Johnson Space Center — public domain: https://svs.gsfc.nasa.gov/31281 |
| `scifi-plexus.mp4` (7 MB) | Glowing particle network / plexus, futuristic tech (Star Trek-like data space) | Pixabay video 27669 by motionstock — Pixabay Content License (free, incl. commercial): https://pixabay.com/videos/particles-plexus-network-glowing-27669/ |
| `blackhole-orbit.webm` (1.2 MB) + `blackhole-orbit-poster.jpg` | Camera orbits a black hole with accretion disk (previous candidate, trimmed silent 720p loop) | NASA SVS 13326/14619 by Jeremy Schnittman, NASA Goddard — public domain, audio stripped: https://svs.gsfc.nasa.gov/13326 |
| `loop-aurora-seamless.mp4` (4.8 MB) | **True seamless loop:** green aurora dancing over snow mountains/starfield, designed to loop forever (20s HD) — closest to the blue-night example image | Pixabay video 292822 by RainMeditateHub — Pixabay Content License (free, incl. commercial): https://pixabay.com/videos/aurora-borealis-green-aurora-292822/ |
| `loop-galaxy-spiral.mp4` (12 MB) | **True seamless loop:** spiral galaxy / deep-space swirl, sci-fi wallpaper motion (10s) | Pixabay video 338848 by doktorkleinmusic — Pixabay Content License (free, incl. commercial): https://pixabay.com/videos/galaxy-spiral-loop-seamless-loop-338848/ |
| `loop-blackhole-stationary.webm` (644 KB) | **True loop:** edge-on accretion disk churning continuously ("GIF and MPEG-4 loop" per NASA), smallest seamless file | NASA SVS 13326 by Jeremy Schnittman — public domain: https://svs.gsfc.nasa.gov/13326 |

## Notes

- All candidates are used muted (no audio) with a dark overlay so form text
  stays readable, plus a static poster for `prefers-reduced-motion` users.
- Final shipping versions should be trimmed to a short seamless loop at
  720p (target ≲2 MB WebM) before wiring into the auth pages.
- A bright mountain-sunrise style (like the GAIA example) is also available
  on Pixabay under the same license, but its bright background fights form
  readability and AverQel’s dark teal identity — aurora matches the brand
  palette (#00ffa3 / #00b8ff) far better.
