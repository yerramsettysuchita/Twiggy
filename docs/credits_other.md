## Fonts, code and design assets

Hand-maintained in `docs/credits_other.md`; `scripts/build_image_manifest.py` appends it to CREDITS.md. Every licence was checked before use; only licences that allow commercial use (MIT, ISC, Apache 2.0, SIL OFL, CC0 or similar).

- **Inter** and **Inter Display** by Rasmus Andersson ([rsms/inter](https://github.com/rsms/inter)), SIL Open Font License 1.1 ([frontend/assets/brand/OFL.txt](/frontend/assets/brand/OFL.txt)). The web app loads Inter through next/font (self-hosted at build time). `frontend/assets/brand/InterDisplay-*.ttf` are used only to draw the wordmark outlines and the Open Graph images; the font files themselves are never served to the browser. Apple's SF Pro is never shipped: Apple devices use their own system copy through the font stack.
- **Twiggy logo, symbol, app icons, splash screens and empty-state illustrations**: original work for this project (`frontend/scripts/brand.mjs`, `frontend/src/components/ds/empty-state.tsx`). Not based on any other company's logo or artwork.
- **opentype.js** 1.3.4, MIT: reads the font to turn the wordmark into SVG paths (build-time script only).
- **sharp** 0.35.6, Apache 2.0: renders the PNG icons, splash screens and compresses screenshots (build time).
- **playwright-core** 1.66.1, Apache 2.0: screenshot and check scripts, driving the locally installed Chrome.
- **Base UI** (@base-ui/react) 1.10.0, MIT: accessible primitives under Sheet, Tabs, Toast and Button.
- **Lucide** icons (lucide-react) 1.96.0, ISC.
- **class-variance-authority** 0.7.1, Apache 2.0: component variants.
- **Next.js** 16.5.3, MIT (`next/og` renders the Open Graph images).
- **Illustrations** (hero thali, meal scene, dish category icons, empty-state spots): owner-generated art made for Twiggy with an AI image tool in one shared style. Until a picture exists, an original SVG drawing made in code is shown. The 3D thali model used earlier was removed on 25 Dec 2026 and is no longer shipped.
- **Onboarding illustrations** (diet, allergies, city): original SVGs for this project (`frontend/src/components/twiggy/onboarding-art.tsx`).
- Techniques learned from public documentation (no code copied): Motion (motion.dev) docs, Radix UI and shadcn/ui docs, Apple Human Interface Guidelines.

## Demo film

The demo video (https://youtu.be/UjAv4S5WhtM) is made with tooling kept outside this repo: Playwright records the real site, FFmpeg
cuts the clips and Remotion renders the film.
- Music: original, synthesised from code for Twiggy (no samples, loops or third-party audio).
- Voice-over generated with Gemini TTS (gemini-3.8-flash-tts, voice en-in-storyteller-11). The lines are ours; it is a
  synthetic voice, not a real person's.
- Screens: the real Twiggy app with the sample account only. The opening's "other app" cards are drawn in Twiggy's own
  style and labelled "Another app · illustrative example"; no other app's name, logo, screens or colours are used.
- Software: Remotion (free for individuals and companies of up to 3 people), Playwright (Apache 2.0), FFmpeg (LGPL/GPL, used as a tool).
