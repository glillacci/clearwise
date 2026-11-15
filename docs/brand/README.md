<picture>
  <source media="(prefers-color-scheme: dark)" srcset="svg/clearwise-logo-reversed.svg">
  <img alt="ClearWise" src="svg/clearwise-logo.svg" width="320">
</picture>

# ClearWise brand

## About the mark

The mark is an open ring that reads as a C and as a lens: seeing the store clearly. A W-shaped trend line rises out through the gap and ends in a dot: the improvement ClearWise helps you find. Together, the C and the W are the project's initials. An earlier version used a three-stroke line; the final version makes it a true W so the initials read clearly.

## Source of truth

The files in `docs/brand/` are the originals. The web app keeps copies:

| Original (in `docs/brand/`) | Copy (in `frontend/`) |
|---|---|
| `svg/favicon.svg` | `public/favicon.svg` |
| `favicon.ico` | `public/favicon.ico` |
| `png/clearwise-app-icon-180.png` | `public/apple-touch-icon.png` |
| `png/clearwise-app-icon-192.png` | `public/icon-192.png` |
| `png/clearwise-app-icon-512.png` | `public/icon-512.png` |
| `svg/clearwise-logo.svg` | `src/assets/logo.svg` |
| `svg/clearwise-logo-reversed.svg` | `src/assets/logo-reversed.svg` |

If the artwork changes, update it here first, then re-copy. Don't edit the artwork files by hand.

## Files

| File | Use |
|---|---|
| `svg/clearwise-logo.svg` | Main logo for light backgrounds |
| `svg/clearwise-logo-reversed.svg` | Logo for dark backgrounds |
| `svg/clearwise-logo-mono.svg` | One colour, for print or embossing |
| `svg/clearwise-mark.svg` | Mark only, light backgrounds |
| `svg/clearwise-mark-reversed.svg` | Mark only, dark backgrounds |
| `svg/clearwise-mark-mono.svg`, `svg/clearwise-mark-mono-white.svg` | Mark only, one colour |
| `svg/clearwise-app-icon.svg`, `png/clearwise-app-icon-*.png` | App icon, PWA icons, GitHub/PyPI avatar |
| `svg/favicon.svg` | Modern favicon; switches to reversed colours when the browser is in dark mode |
| `favicon.ico`, `png/favicon-16.png`, `png/favicon-32.png` | Fallback favicons |
| `png/clearwise-logo-1200w.png`, `png/clearwise-logo-reversed-1200w.png` | For places that don't take SVG |
| `png/clearwise-social-preview.png`, `svg/clearwise-social-preview.svg` | GitHub social preview, 1280×640. The PNG is uploaded under Settings → General → Social preview; the SVG is its source |

The wordmark is converted to outlines, so the files don't need the font installed.

## Colours

| Role | Hex |
|---|---|
| Ink | `#0E1A2B` |
| Accent (light backgrounds) | `#0F766E` |
| Accent (dark backgrounds) | `#2DD4BF` |
| Light surface | `#F5F6F8` |

## Type

- Wordmark: Space Grotesk SemiBold (600), tracking −3.5%. "Clear" in ink, "Wise" in accent.
- UI and body text: Inter.
- Both are free under the SIL Open Font License.

## Rules of thumb

- Leave clear space around the logo at least as wide as the ring's stroke × 2.
- Below 24 px, use the app icon (mark on an ink square) instead of the bare mark.
- Don't recolour the ring and the W the same accent colour, stretch the mark, or add effects.

## HTML snippets

Favicons, as used in `frontend/index.html` (the paths are the web app's copies listed above):

```html
<link rel="icon" href="/favicon.ico" sizes="32x32">
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
<link rel="manifest" href="/manifest.webmanifest">
<meta name="theme-color" content="#0E1A2B">
```

Logo in a GitHub README that follows the reader's light/dark theme (paths relative to the repo root):

```html
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/brand/svg/clearwise-logo-reversed.svg">
  <img alt="ClearWise" src="docs/brand/svg/clearwise-logo.svg" width="320">
</picture>
```

## Use of the name and logo

The code is licensed under the Apache License 2.0 (see [`LICENSE`](../../LICENSE)). That licence covers the code only and does not grant rights to the ClearWise name or logo. You may use the name and logo to refer to the project, but not to suggest endorsement or to brand a fork or derivative product.
