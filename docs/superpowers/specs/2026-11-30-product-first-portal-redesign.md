# Product-First Portal Redesign

## Intent

Make the StudyForge brand and real product interface the first things a visitor
sees, then explain what the tools do. Remove the long scroll-controlled process
narrative in favor of a static, scannable set of entry points.

## Direction

1. User and task: students and researchers on desktop or mobile who need to
   understand the integrated toolset and start using it.
2. Main subject and action: centered StudyForge brand, then the real workbench;
   primary actions are Windows download and Web entry.
3. Familiar baseline: a landing page introduces the product with a short hero.
   The chosen structure follows that expectation and removes the previous
   multi-screen scroll narrative.
4. Direction: calm, product-first, research-instrument precision. The real UI is
   the visual evidence; copy supports it instead of outranking it. Products are
   grouped by actual task entry instead of a fabricated linear workflow.
5. Type and color: existing Bahnschrift/Aptos stack; release blue fades into the
   same mineral black used by all following sections; mint remains the action
   color, blue-gray carries labels and secondary information.
6. Motion: download menu opens from the trigger in 180ms with the existing strong
   ease-out curve; static cards lift 3px on fine pointers; overlapping learning
   screenshots put the hovered image above its neighbor.

## Information Architecture

1. Centered StudyForge hero: brand, “创新集成学习空间”, download/Web actions.
2. Full product screenshot.
3. Product description below the screenshot.
4. Three product principles.
5. Complete feature entry grid: Today, AI, calendar, materials, practice,
   literature, and growth. The grid is two columns, with growth as a final wide
   evidence card.
6. Detailed capability sections.
7. Web/Desktop comparison.
8. Web gallery: today, calendar, reader, and practice screenshots.
   Desktop gallery: local workspace and execution/Diff screenshots.
9. Feature descriptions are merged into the entry grid to avoid a duplicate
   scenario section.
10. Principles, future status, a frame-free final CTA, and a team section with
    StudyForge and 项目团队 on separate lines.

## Interaction Rules

- Windows download is the primary part of a split control.
- The adjacent disclosure opens a “macOS 版本” item with muted “敬请期待” text.
- The disclosure uses a line-chevron SVG that stays fixed and opens from its trigger.
- The menu closes on Escape or an outside pointer press.
- No scroll-pinned or scroll-scrubbed narrative remains.
- No feature section carries a unique card frame; the Growth section follows the
  same row grammar as other features.
- Screenshot hover moves no more than 4px and is disabled on touch.
- Navigation begins at the product-stage width, then contracts symmetrically after
  scrolling. Side gaps use equal flexible tracks and remain larger than inner links.

## Non-Goals

- No business logic, authentication or database changes.
- No fabricated macOS download.
- No additional dependency.
- No experimental-data claim beyond the explicit coming-soon label.

## Acceptance

- Hero reads StudyForge → “创新集成学习空间” → actions → screenshot → description.
- Seven entry cards present the complete task entry set; they collapse to one
  column on narrow screens.
- Download menu works with pointer, Escape and outside click.
- Brand-to-nav and docs-to-account gaps are numerically equal.
- Web and Desktop screenshot selectors work by mouse and keyboard.
- Every product screenshot except the intentionally cropped Growth preview uses
  its natural aspect ratio. Rounded corners stay at 12–14px and never crop content.
- Desktop and changelog use the same floating navigation shell as the homepage.
- Changelog has date/text filtering and an independently scrolling log viewport.
- Support has its own route, real WeChat appreciation QR and a truthful project note.
- No scroll-pinned section remains.
- Existing screenshots, tabs and responsive behavior remain functional.
