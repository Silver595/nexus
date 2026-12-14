# Design system

Follow [AL_SLOP.md](../AL_SLOP.md). The approved canvas is #F7F7F4. The exact approved tokens are in [styles.css](../frontend/src/styles.css). The additional focus and control-outline color is #465B3C.

Use IBM Plex Mono, with normal text at weight 400 and headings or control emphasis at weight 500. The two WOFF2 files were encoded from the workspace's licensed IBM Plex Mono TTF files and carry the original [SIL Open Font License](../frontend/public/assets/OFL-IBM-Plex-Mono.txt). Load the build's local font files with swap behavior.

Use the 4px spacing scale, 14px normal text, 13px table text, 12px secondary text, and visible keyboard focus. Keep content flat, align labels with controls, and let the asset table scroll horizontally on smaller screens. Indicate statuses in text as well as color.

Calculated contrast for the foundation screen is 11.67:1 for text on canvas, 9.33:1 for text on sage, and 6.93:1 for the focus outline against canvas.
