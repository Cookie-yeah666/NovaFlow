# Third-Party Notices

## LibreTV

- Repository: https://github.com/LibreSpark/LibreTV
- Pinned commit: `ddb96fda25c3d671b9277fe2c23ec698176edc55`
- Version: `2.24.1`
- License: GNU Affero General Public License v3.0 or later

NovaFlow's native watch page does not copy LibreTV's React/Next.js
components. LibreTV 2.24.1 is retained as a loopback-only compatibility
sidecar for legacy rollback endpoints. The upstream source and AGPL license
remain available under `integrations/libretv/`.

Desktop release builds include a compiled LibreTV standalone bundle. The
corresponding source remains in this repository and at the upstream repository
and pinned commit above.

## Node.js

- Runtime binary: `desktop/src-tauri/resources/runtime/node.exe`
- Version: `24.18.0`
- License: MIT and the bundled third-party licenses listed by the Node.js project
- License text: `desktop/src-tauri/resources/runtime/NODE_LICENSE.txt`

Node.js is bundled so Desktop users do not need a separate system Node.js
installation. The LibreTV standalone dependency tree retains its package
license files inside the packaged runtime.

## hls.js

- Repository: https://github.com/video-dev/hls.js
- Runtime asset: `static/vendor/hls/hls.min.js`
- License: Apache License 2.0

hls.js is vendored for HLS playback and browser-side playlist handling. The
upstream license is included at `static/vendor/hls/LICENSE`.

## mux.js

- Repository: https://github.com/videojs/mux.js
- Runtime asset: `static/vendor/mux/mux.min.js`
- License: Apache License 2.0

mux.js is vendored for browser-side TS-to-MP4 transmuxing in the watch
downloader. The upstream license is included at `static/vendor/mux/LICENSE`.

## mpegts.js

- Repository: https://github.com/xqq/mpegts.js
- Runtime asset: `static/vendor/mpegts/mpegts.js`
- License: Apache License 2.0

mpegts.js is vendored for HTTP-FLV live playback. The upstream license is
included at `static/vendor/mpegts/LICENSE`.

## Career Agent

The Beisen field mapping in `app/internships/sources/beisen.py` is adapted from
`mengxi111/career-agent`'s `crawlers/beisen.py`.

- Repository: https://github.com/mengxi111/career-agent
- License: MIT
- Copyright: Copyright (c) 2026 Career Agent contributors

The MIT license permits use, modification and redistribution provided the
copyright and permission notice are retained. This project does not import
Career Agent as a runtime dependency.
