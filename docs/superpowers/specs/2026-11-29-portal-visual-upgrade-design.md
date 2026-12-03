# StudyForge Portal Visual Upgrade Design

## Intent

Make the official StudyForge portal feel like evidence of a mature product, not a generic AI SaaS landing page. Keep the existing dark mineral palette, mint signal and workspace-window language. Replace abstract product mockups with real StudyForge screens and make the relationship between Web and Desktop concrete.

## Goals

- Explain the product within the first viewport.
- Show real Web, AI, literature, science, growth and Desktop interfaces.
- Turn the learning-to-research workflow into one scroll-driven narrative.
- Add a meaningful Web/Desktop comparison.
- Preserve responsive behavior and reduced-motion accessibility.
- Keep all links honest and current.

## Non-goals

- No framework migration.
- No business API or authentication changes.
- No fabricated metrics, testimonials, customers or screenshots.
- No global Lenis smoothing.
- No decorative animation that competes with reading.

## Visual Direction

The page is a precision research instrument rather than a generic software brochure. Dark mineral surfaces carry the page; mint marks interaction and progress; the existing gold in the brand favicon appears sparingly as an editorial signal. Real product windows are the only dominant imagery. Large typography is left-aligned to create a strong reading spine, while product stages use asymmetrical, content-driven layouts rather than one repeated card geometry.

## Information Architecture

1. Navigation with real product, capability, Web/Desktop and login links.
2. Full-width product-stage hero with switchable real screens.
3. Connected-workflow manifesto.
4. Scroll-pinned four-stage narrative: capture, plan, execute, preserve.
5. Learning and focus evidence section.
6. AI and Desktop Coding Agent section.
7. Literature, PDF and Science section.
8. Growth and portfolio section.
9. Interactive Web/Desktop comparison.
10. Real scenario flows.
11. Final CTA and Footer.

## Motion

- One entrance sequence for the hero; content must remain readable during motion.
- 180–260ms interface transitions for product tabs using transform/opacity and strong ease-out.
- One GSAP ScrollTrigger pinned narrative. Progress maps directly to scrolling and reverses naturally.
- Section-level reveals are content-specific only where they explain hierarchy or workflow.
- Pointer depth is limited to the hero product stage and disabled for touch/reduced motion.
- `prefers-reduced-motion` removes pinning, parallax and positional motion while retaining immediate state changes and content.

## Assets

Only clipped main-content areas from verified StudyForge screenshots are used, or fresh isolated preview captures. Sidebars containing user identity are omitted or cropped. All raster assets are converted to WebP and limited to the resolution needed for their display size.

## Responsive Strategy

- Desktop: full product stage, layered editorial spacing, asymmetric image/text relationships.
- Tablet: preserve screenshot readability and collapse external decorations.
- Mobile: convert the pinned narrative to a normal sequence; product tabs scroll horizontally only if needed; no page-level horizontal overflow; controls fit within 360px.

## Acceptance

- Desktop 1920, 1440, 1366 and 1280.
- Tablet 1024 and 768.
- Mobile 390 and 360.
- Product tabs and navigation work.
- No image-loading failures or console errors.
- Reduced motion leaves all content visible and usable.
- Formal data remains unchanged.
