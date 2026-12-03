# StudyForge Product-First Portal Redesign Report

Date: 2026-11-30

## Direction

The portal now opens with the StudyForge brand, a concise “创新集成学习空间”
subtitle, the two primary actions and the real workbench before detailed copy.
The visual language stays close to the existing release-stage design.

## Implemented

- Centered StudyForge hero.
- Windows download split control with a macOS Apple Silicon disclosure marked
  “敬请期待”.
- Product screenshot shown before the explanatory paragraph.
- Complete seven-entry feature grid replacing the scroll-pinned narrative:
  Today, AI, calendar, materials, practice, literature and growth.
- Shared hover behavior for screenshot cards.
- Learning screenshot stacking changes with pointer hover.
- Growth section aligned with other feature rows and no longer uniquely framed.
- AI execution callout removed from screenshot artwork; execution details remain
  in the explanatory copy.
- Detailed feature descriptions for calendar, practice, materials, AI, literature,
  achievement system and reports.
- Unfinished experiment data is omitted from active entry cards and appears only
  in the later roadmap as coming soon.
- Continuous black page surface after the blue-to-black hero transition.
- More comfortable vertical rhythm and line lengths in feature copy.
- Web and Desktop now use multi-screenshot selectors with real interface evidence.
- Navigation contracts symmetrically after scrolling and keeps equal side gaps.
- Decorative SF symbol and the framed final CTA were removed.
- Team section redesigned without a section number, with StudyForge and 项目团队 on
  separate lines plus focused member responsibilities.
- Team responsibilities are now expandable rows instead of permanently visible
  explanatory labels.
- Desktop and changelog pages now share the same floating navigation, brand and dark
  surface language as the homepage.
- Desktop hero title is reduced to one line.
- Changelog title is reduced to one line; date/text filtering and an independently
  scrolling log viewport avoid page-scroll conflicts.
- Support page added with the user-provided WeChat appreciation QR and transparent
  project context.
- Screenshot framing now preserves natural image ratios everywhere except the
  deliberately cropped Growth preview.

## Skills Applied

- `oil-ui`: product-first persuasion structure, content hierarchy, static entry
  cards, surface consistency and browser visual review.
- `emil-design-eng`: disclosure origin, 180ms menu transition, button press
  feedback and restrained pointer hover behavior.
- `humanizer`: removed sales-style slogan patterns and over-literal workflow
  language.

## Motion

- No scroll-scrubbed or pinned animation remains.
- Download disclosure opens from its trigger with transform and opacity.
- Buttons retain subtle press feedback.
- Screenshot hover moves at most 3–4px and runs only on fine pointers.
- Reduced motion preserves all content and state changes without positional
  animation.

## Verification

- Browser widths: 1920, 1680, 1440, 1366, 1280, 1024, 768, 390 and 360.
- Horizontal overflow: 0 at every width.
- Console errors: 0.
- Page errors: 0.
- Broken images: 0.
- Download menu open/Escape/outside-close: pass.
- Seven static entry cards: pass.
- Navigation side-gap equality and product-edge alignment: pass.
- Web and Desktop multi-screenshot switching: pass.
- Hero and entry screenshots: natural aspect ratio checks pass.
- Download and changelog title single-line checks: pass.
- Changelog outer-page and inner-log scroll separation: pass.
- Support QR image load and natural aspect ratio: pass.
- Hovered learning screenshot layer switch: pass.
- Reduced motion: four cards and all content remain visible.
- Static portal and product-boundary tests: pass.
- JavaScript syntax: pass.

## Evidence

Screenshots:

`artifacts/portal-entry-grid-20261130/`

Key files:

- `desktop-hero-1440.png`
- `desktop-hero-download-menu.png`
- `desktop-entry-grid.png`
- `desktop-entry-grid-1366x768.png`
- `desktop-capabilities.png`
- `desktop-team.png`
- `desktop-full-page.png`
- `viewport-390x844-full.png`

## Review Status

The current thread does not permit dispatching an independent visual reviewer.
The implementation was reviewed against the real screenshots and automated browser
checks. No backend or formal user data changed.
