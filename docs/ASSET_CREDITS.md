# Landing demonstration media

`headbop/static/demo-photo.jpg` is a photograph by **Ronê Ferreira**,
“Man with Wristwatch and in Headphones”, downloaded December 5, 2026:

- Source: https://www.pexels.com/photo/man-with-wristwatch-and-in-headphones-19338623/
- License: https://www.pexels.com/license/

The Pexels License applies to this photo and its derived demo video; they are not
relicensed under the repository's MIT license. Pexels permits website/product
promotion and modification, but prohibits implying endorsement by depicted people
or brands. This is sample media, not a customer testimonial or endorsement.
A visible source credit links to the photo on the landing page. Both files are
served locally; visiting the landing page makes no request to Pexels.

`headbop/static/demo-motion.mp4` is a six-second animation of that photo generated
by Headbop's v2 renderer, whole-image mode, Smooth, 120 BPM, intensity 0.65,
720-pixel output, 24 FPS and no squash. It is not a head-segmentation example.
The offline build uses a synthetic beat grid; the published video has no audio
track. The interface explicitly labels it as silent.

Reproduce with FFmpeg and the development dependencies installed:

```sh
PYTHONPATH=. python scripts/build_landing_demo.py
```

The original file is retained as the static poster. Reduced-motion visitors see
that poster without downloading the MP4 until they choose play. Offscreen or
background playback is paused. Playback failure keeps the original photo visible.
