# Portal Copy Alignment Design

## Intent

Keep the existing dark release-stage visual language and real product screenshots,
while tightening the page typography and correcting claims that imply all modules
are already connected as one automatic workflow.

## Goals

- Put the product definition in the hero within one glance.
- Reduce the hero and section title scale to Chinese-readable ranges.
- Place the hero title on the left and its supporting explanation on the right.
- Present four independent common entry points instead of one mandatory workflow.
- Keep real screenshots, product tabs, Web/Desktop switching and restrained motion.
- State current capability boundaries without roadmap or cross-module overclaims.

## Non-Goals

- No product business logic, authentication or database changes.
- No visual theme replacement.
- No fabricated screenshots, metrics, testimonials or download links.
- No new animation dependency.

## Approaches

1. Full redesign with a new information architecture: rejected because the current
   visual direction is already approved and the user asked for copy/position changes.
2. Copy-only edits: rejected because the hero hierarchy and several left/right text
   widths remain unbalanced at laptop sizes.
3. Compact editorial pass: chosen. Preserve all existing visual components and add
   focused layout/type overrides for copy and responsive reading rhythm.

## Content Rules

- The hero names the integrated tools: tasks, calendar, materials, practice, AI,
  literature, data analysis and research tools.
- The page says modules can be used independently and share an account/workspace.
- The page does not claim automatic handoff, shared model context or cross-platform
  sync when those behaviors are not verified.
- Literature and Science are presented as separate workspaces for related research
  tasks, not as an automatic end-to-end pipeline.
- Growth claims only source-backed records already consumed by the growth archive.

## Visual Rules

- Hero title: `clamp(2.75rem, 4.2vw, 3.5rem)`.
- Section titles: approximately 36 through 46 pixels.
- Feature titles: approximately 28 through 34 pixels.
- Desktop hero uses a two-column title/summary relationship; mobile stacks naturally.
- Existing screenshots and the release-stage window remain the dominant imagery.

## Acceptance

- Existing product screenshots and visual interactions remain intact.
- No horizontal overflow at 1920, 1680, 1440, 1366, 1280, 1024, 768, 390 or 360.
- No console or page errors.
- Old fixed-process claims are absent.
- Reduced-motion keeps all content visible.
