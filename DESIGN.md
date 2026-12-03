---
name: Doon University Digital Archive
description: Material Design 3 tonal academic archive with Dual-Truth Vision-OCR exam paper inspection
colors:
  primary: "#22488A"
  on-primary: "#FFFFFF"
  primary-container: "#D9E2FF"
  on-primary-container: "#081C46"
  secondary: "#535E72"
  secondary-container: "#D8E2F6"
  on-secondary-container: "#101B2C"
  tertiary: "#0F6D60"
  tertiary-container: "#BEEFE4"
  on-tertiary-container: "#00201B"
  surface: "#F5F7FB"
  surface-container-lowest: "#FFFFFF"
  surface-container-low: "#EEF2F8"
  surface-container: "#E7ECF5"
  surface-container-high: "#DFE6F2"
  on-surface: "#141820"
  on-surface-variant: "#4A5160"
  outline-variant: "#D0D5DF"
  highlight: "#FDE047"
  bookmark-gold: "#D97706"
  pdf-backdrop: "#525659"
  sheet-ink-muted: "#1F2937"
  sheet-rule: "#CBD5E1"
  sheet-sub: "#475569"
  diagram-bg: "#FFFBEB"
  diagram-border: "#FDE68A"
  diagram-ink: "#78350F"
  scrim: "rgba(0, 0, 0, 0.48)"
typography:
  hero-sm:
    fontFamily: "Figtree, system-ui, sans-serif"
    fontSize: "1.75rem"
    fontWeight: 700
    lineHeight: "1.15"
  hero-lg:
    fontFamily: "Figtree, system-ui, sans-serif"
    fontSize: "2.25rem"
    fontWeight: 700
    lineHeight: "1.15"
  browse-title:
    fontFamily: "Figtree, system-ui, sans-serif"
    fontSize: "22px"
    fontWeight: 700
    lineHeight: "1.25"
  view-title:
    fontFamily: "Figtree, system-ui, sans-serif"
    fontSize: "18px"
    fontWeight: 700
    lineHeight: "1.25"
  empty-title:
    fontFamily: "Figtree, system-ui, sans-serif"
    fontSize: "17px"
    fontWeight: 700
    lineHeight: "1.3"
  title:
    fontFamily: "Figtree, system-ui, sans-serif"
    fontSize: "16px"
    fontWeight: 700
    lineHeight: "1.3"
  sheet-uni:
    fontFamily: "Source Serif 4, Georgia, serif"
    fontSize: "15px"
    fontWeight: 700
    lineHeight: "1.3"
  search-input:
    fontFamily: "Figtree, system-ui, sans-serif"
    fontSize: "14.5px"
    fontWeight: 400
    lineHeight: "1.4"
  body:
    fontFamily: "Figtree, system-ui, sans-serif"
    fontSize: "13.5px"
    fontWeight: 400
    lineHeight: "1.45"
  paper:
    fontFamily: "Source Serif 4, Georgia, serif"
    fontSize: "13.5px"
    fontWeight: 400
    lineHeight: "1.52"
  code:
    fontFamily: "JetBrains Mono, ui-monospace, monospace"
    fontSize: "12px"
    fontWeight: 700
    lineHeight: "1.2"
  micro-label:
    fontFamily: "Figtree, system-ui, sans-serif"
    fontSize: "11px"
    fontWeight: 700
    lineHeight: "1.2"
rounded:
  xs: "2px"
  sm: "6px"
  md: "8px"
  lg: "14px"
  xl: "16px"
  card: "18px"
  search: "28px"
  pill: "999px"
spacing:
  xs: "6px"
  sm: "10px"
  md: "14px"
  lg: "20px"
components:
  button-primary:
    backgroundColor: "{colors.primary}"
    textColor: "{colors.on-primary}"
    rounded: "{rounded.pill}"
    padding: "0 14px"
    height: "40px"
  button-tonal:
    backgroundColor: "{colors.secondary-container}"
    textColor: "{colors.on-secondary-container}"
    rounded: "{rounded.pill}"
    padding: "0 14px"
    height: "40px"
  chip-filter:
    backgroundColor: "{colors.surface-container-lowest}"
    textColor: "{colors.on-surface-variant}"
    rounded: "{rounded.md}"
    height: "32px"
    padding: "0 12px"
  badge-ocr:
    backgroundColor: "{colors.tertiary-container}"
    textColor: "{colors.on-tertiary-container}"
    rounded: "{rounded.pill}"
    padding: "3px 9px"
---

# Design System: Doon University Digital Archive

## Overview

**Creative North Star: "The Daylight Tonal Reading Room"**

The Doon University Digital Archive adapts Material Design 3 (Material You) tonal surface layering to an academic examination vault. Instead of stacking noisy borders or floating dark-mode shadows over dense file listings, regions separate through stepped cool-indigo neutral surfaces—lifting the active paper sheet (`#FFFFFF`) cleanly above the navigation rail (`#EEF2F8`) and the workspace ground (`#F5F7FB`).

The visual voice bridges fast operational lookup with quiet archival authority: UI controls use crisp geometric sans typography and pill indicators, while reconstructed examination papers inside the Dual-Truth Inspector shift immediately into authoritative serif typography topped by the official Doon University crest.

**Key Characteristics:**
- Stepped Material 3 tonal surface hierarchy across light and dark reading themes
- Pill-shaped search bar, navigation indicators, and segmented view controls
- Distinct Alpine-Teal tertiary container strictly reserved for Vision-OCR verified state
- Crisp academic serif examination sheet (`Source Serif 4`) inside the right-hand inspector

## Colors

The palette is seeded from Doon University academic indigo-slate, paired with a reserved alpine-teal tertiary role for verified OCR status.

### Primary
- **Academic Sapphire** (`#22488A`): Primary action buttons, active focus rings, and selected table row indicators (`#D9E2FF` primary container on `#081C46` text).

### Secondary
- **Slate Blue-Gray** (`#535E72`): Active semester filter chips and secondary tonal containers (`#D8E2F6`).

### Tertiary
- **Alpine Verification Teal** (`#0F6D60`): Reserved exclusively for `OCR Ready` status pills, live server connection badges, and department OCR coverage dots (`#BEEFE4` container).

### Neutral
- **Daylight Surface** (`#F5F7FB`): Main workspace canvas.
- **Navigation Rail Tone** (`#EEF2F8`): Persistent left navigation rail and inspector background.
- **Table & Paper Surface** (`#FFFFFF`): Elevated card table container and clean reconstructed exam sheets.
- **Hairline Outline Variant** (`#C4C6D0`): Subtle structural dividers (`1px solid`).

**The Reserved Teal Rule.** Alpine Teal (`#0F6D60`) never decorates generic buttons or navigation chrome; it signals only Vision-OCR verification and live server status.

## Typography

**Display & UI Font:** `Figtree` (with `system-ui`, `-apple-system`, `sans-serif` fallback)
**Exam Paper Font:** `Source Serif 4` (with `Georgia`, `Times New Roman`, serif fallback)
**Code & Metadata Font:** `JetBrains Mono` (with `ui-monospace`, `monospace` fallback)

**Character:** Friendly, legible geometric-humanist UI paired with classical university print-sheet serif inside reconstructed papers and tabular monospace for course codes (`CSS-101`, `CEC-152`).

### Hierarchy
- **Brand & Inspector Title** (700, `16px`, `1.3`): App bar brand and active paper heading.
- **Body & Table Cells** (400–600, `13.5px`, `1.45`): Paper titles, department names, and filter controls.
- **Course Codes & Keyboard Hints** (700, `12px`, `1.2`, tabular-nums): Monospace course code chips, dates, sizes, and marks weights.
- **Section Labels** (700, `11px–11.5px`, uppercase, `0.05em–0.06em` tracking): Rail category headers and sticky table column heads.

## Layout

Desktop uses a persistent two-column shell (`272px` Navigation Rail + fluid Main Column) that splits dynamically into a three-pane workbench (`minmax(420px, 0.92fr)` list + `minmax(480px, 1.08fr)` Dual-Truth Inspector) when a paper is selected, with an expand toggle to inspect full-width. On viewports `<= 1120px`, the inspector takes full workspace width; below `860px`, the navigation rail slides out as a modal drawer.

## Elevation & Depth

Depth is conveyed primarily through Material 3 tonal surface stepping (`#F5F7FB` -> `#EEF2F8` -> `#E7ECF5` -> `#FFFFFF`), supplemented by restrained ambient elevation (`0 1px 3px rgba(16, 24, 40, 0.08), 0 1px 2px rgba(16, 24, 40, 0.04)`) on table cards, active segmented buttons, and exam sheets.

**The Tonal-First Rule.** Do not add heavy borders or drop shadows around individual table rows or filter chips; rely on background container contrast and subtle state-layer hover tints (`rgba(34, 72, 138, 0.08)`).

## Shapes

- **Search Bar, Nav Indicators, Primary Buttons, Status Pills:** Full pill (`999px` / `28px`).
- **Filter Chips & Course Code Badges:** Soft Material 3 small-medium radius (`6px–8px`).
- **Data Table & Document Panels:** Generous container rounding (`14px–16px`).

## Components

### Buttons
- **Shape:** Full pill (`999px`) at `40px` height (`0 14px` padding).
- **Primary:** Solid `#22488A` fill with `#FFFFFF` label (`Open PDF`, `Run Vision OCR`).
- **Outlined / Secondary:** `#FFFFFF` surface with `1px solid #C4C6D0` outline and subtle primary hover state layer.

### Chips
- **Style:** `32px` height, `8px` radius, `#FFFFFF` resting background with `#C4C6D0` stroke.
- **State:** Active semester chip switches to `#D8E2F6` fill with `#101B2C` bold ink; `OCR Verified` chip switches to `#BEEFE4` fill.

### Inputs / Fields
- **Style:** `46px` tall pill search field (`#DFE6F2` resting fill, `28px` radius) transitioning to `#FFFFFF` with `#22488A` stroke on focus.

### Dual-Truth Exam Inspector
- **Style:** Split side sheet pairing an embedded PDF viewer for the original scanned pages with a live-rendered A4 academic sheet (`Source Serif 4`) displaying the extracted Doon University crest (`assets/doon_university_crest.png`), exam metadata, horizontal time/marks rule, and right-aligned question marks.

## Do's and Don'ts

### Do:
- **Do** keep tabular numerals (`font-variant-numeric: tabular-nums`) on all dates, counts, sizes, and question marks.
- **Do** preserve the Doon University crest and serif typography inside reconstructed papers regardless of dark/light UI theme.
- **Do** allow every workflow to degrade gracefully when opened offline over `file://`.

### Don't:
- **Don't** replace the alpine-teal OCR verification indicator with generic blue badges.
- **Don't** wrap individual table rows in nested cards or heavy borders.
- **Don't** render eyebrow kickers above section titles or use decorative emoji in place of crisp SVG icons.
