# Synthetic recording for browser tests

`review-demo.webm` is a generated 3-second VP9/WebM clip at 960 × 540 and 12 fps,
without audio. It contains only geometric shapes, VoxReady colors and the label
«Grabacion sintetica». It contains no real recording, people or credentials.

Generated locally with FFmpeg 9.0.1 using the `color`, `drawbox` and `drawtext`
filters, the installed Arial font and `libvpx-vp9` (`-crf 40 -b:v 0 -an`). No font
file is distributed. FFmpeg is not required to run the tests: the fixture is
already encoded, and the browser route fulfills it from this local file.

The file is explicitly exempted from the repository's general video ignore rule.
It is never served by the production application or fetched from Azure.
