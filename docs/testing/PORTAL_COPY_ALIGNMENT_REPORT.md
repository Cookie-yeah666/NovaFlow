# StudyForge Portal Copy Alignment Report

Date: 2026-11-30

## Result

The existing dark product-stage direction is retained. The portal now explains what
StudyForge integrates, reduces oversized display type, and removes unsupported claims
that every module forms one automatic workflow.

## Changed

- Hero: moved from a centered oversized poster title to a compact left-title,
  right-summary composition above the full-width product stage.
- Hero actions: `立即体验 Web` and `了解核心功能`; Windows and macOS status remain
  small supporting links.
- Value section: replaced the five-step process strip with tool integration, AI
  assistance and saved-record principles.
- Four-entry narrative: presented as independent starting points rather than a
  mandatory sequence.
- Capability copy: keeps learning, AI, literature/Science and growth honest to their
  current data boundaries.
- Web/Desktop: describes runtime boundaries without claiming automatic synchronization.
- Scenarios: keeps literature inside literature workflows rather than implying an
  automatic literature-to-report pipeline.
- Final CTA and footer: uses one-entry-at-a-time language.

## Visual Changes

- Hero title: `clamp(2.75rem, 4.2vw, 3.5rem)`.
- Section titles: `clamp(2.25rem, 3.1vw, 2.875rem)`.
- Feature titles: `clamp(1.75rem, 2.45vw, 2.125rem)`.
- Desktop hero: title/summary two-column grid.
- Tablet/mobile hero: natural vertical stack.
- Added a three-column value band under the opening statement.

No screenshot was replaced or generated. Existing verified product WebP assets remain.

## Verification

- Browser viewports: 1920×1080, 1680×1050, 1440×900, 1366×768, 1280×800,
  1024×768, 768×1024, 390×844 and 360×800.
- Horizontal overflow: 0 at every viewport.
- Console errors: 0.
- Page errors: 0.
- Broken images: 0.
- Product tabs, scroll narrative, Web/Desktop switching and mobile menu: pass.
- Reduced motion: content visible and scroll pinning removed.
- Static portal test: pass.
- JavaScript syntax check: pass.
- `git diff --check`: pass.

## Evidence

Screenshots are under:

`artifacts/portal-copy-pass-20261130/`

Primary files:

- `desktop-hero-1440.png`
- `desktop-full-page.png`
- `desktop-flow-story.png`
- `viewport-1680x1050.png`
- `viewport-1366x768.png`
- `viewport-390x844.png`
- `viewport-360x800.png`

## Remaining Limits

- The existing screenshots reflect the current product UI at capture time and should
  be refreshed when major product screens change.
- Cross-module workflow claims are intentionally withheld until the product has
  verified direct handoffs between those modules.
