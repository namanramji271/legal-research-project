---
name: LexBridge
description: Indian criminal-law precedent, read under the new code. Navy ink on fresh paper, section numbers as the hero.
colors:
  fresh-paper: "#f6f7f6"
  card-paper: "#fcfcfb"
  shade-paper: "#eceeed"
  hairline: "#d8dcdf"
  navy-ink: "#102043"
  slate-ink: "#4a5266"
  faint-grey: "#8a909c"
  brass-accent: "#a17f2b"
  ipc-ochre: "#7a5a1e"
  ipc-ochre-tint: "#f1e5c9"
  bns-petrol: "#235a68"
  bns-petrol-tint: "#d7e7ea"
  caution-amber: "#c78812"
  caution-ink: "#7a5206"
  caution-tint: "#f9e8c3"
  notice-ink: "#4a5266"
  notice-tint: "#eceeed"
  info-ink: "#4a5266"
  error-oxblood: "#7c1d2b"
  error-tint: "#f6e0e2"
  ok-green: "#2f6b48"
  focus-blue: "#2b5bd1"
  navy-field: "#102043"
  navy-field-raised: "#172a52"
  on-field: "#f1f3f6"
  on-field-muted: "#c0cce4"
  field-ochre: "#e6c57e"
  field-petrol: "#8fd0dc"
  field-focus: "#b8cdfb"
  field-sheet: "#203654"
  caution-on: "#1a1405"
typography:
  display-number:
    fontFamily: "Albert Sans, Segoe UI, sans-serif"
    fontSize: "clamp(5.5rem, 16vw, 12.5rem)"
    fontWeight: 800
    lineHeight: 0.85
    letterSpacing: "-0.04em"
    fontFeature: "lnum, tnum"
  display-hero:
    fontFamily: "Albert Sans, Segoe UI, sans-serif"
    fontSize: "clamp(2.3rem, 4.8vw, 4rem)"
    fontWeight: 800
    lineHeight: 1.02
    letterSpacing: "-0.03em"
  headline-section:
    fontFamily: "Albert Sans, Segoe UI, sans-serif"
    fontSize: "clamp(2rem, 3.8vw, 3.1rem)"
    fontWeight: 800
    lineHeight: 1.04
    letterSpacing: "-0.03em"
  title-page:
    fontFamily: "Albert Sans, Segoe UI, sans-serif"
    fontSize: "1.625rem"
    fontWeight: 800
    lineHeight: 1.15
    letterSpacing: "-0.025em"
  title-block:
    fontFamily: "Albert Sans, Segoe UI, sans-serif"
    fontSize: "1.19rem"
    fontWeight: 700
    lineHeight: 1.3
    letterSpacing: "-0.01em"
  body-landing:
    fontFamily: "Albert Sans, Segoe UI, sans-serif"
    fontSize: "17px"
    fontWeight: 400
    lineHeight: 1.6
  body-ui:
    fontFamily: "Albert Sans, Segoe UI, sans-serif"
    fontSize: "0.94rem"
    fontWeight: 400
    lineHeight: 1.5
  reading:
    fontFamily: "Literata, Georgia, serif"
    fontSize: "1.095rem"
    fontWeight: 400
    lineHeight: 1.7
  reading-title:
    fontFamily: "Literata, Georgia, serif"
    fontSize: "1.08rem"
    fontWeight: 600
    lineHeight: 1.35
  reading-showcase:
    fontFamily: "Literata, Georgia, serif"
    fontSize: "clamp(1.15rem, 1.8vw, 1.38rem)"
    fontWeight: 400
    lineHeight: 1.75
  control:
    fontFamily: "Albert Sans, Segoe UI, sans-serif"
    fontSize: "1rem"
    fontWeight: 700
    lineHeight: 1.2
  wordmark:
    fontFamily: "Albert Sans, Segoe UI, sans-serif"
    fontSize: "1.35rem"
    fontWeight: 800
    letterSpacing: "-0.03em"
  label:
    fontFamily: "Albert Sans, Segoe UI, sans-serif"
    fontSize: "0.845rem"
    fontWeight: 600
  fine:
    fontFamily: "Albert Sans, Segoe UI, sans-serif"
    fontSize: "0.78rem"
    fontWeight: 400
rounded:
  chip: "4px"
  small: "6px"
  control: "8px"
  popover: "10px"
  card: "12px"
  pill: "999px"
spacing:
  hair: "0.35rem"
  tight: "0.5rem"
  snug: "0.9rem"
  block: "1.4rem"
  gutter: "clamp(1rem, 4vw, 3rem)"
  section: "clamp(4rem, 8vw, 6.5rem)"
components:
  button-primary:
    backgroundColor: "{colors.navy-ink}"
    textColor: "{colors.fresh-paper}"
    rounded: "{rounded.pill}"
    padding: "0.75rem 1.35rem"
  button-quiet:
    backgroundColor: "transparent"
    textColor: "{colors.navy-ink}"
    rounded: "{rounded.pill}"
    padding: "0.75rem 1.35rem"
  button-quiet-hover:
    backgroundColor: "{colors.shade-paper}"
  button-app:
    backgroundColor: "{colors.navy-ink}"
    textColor: "{colors.fresh-paper}"
    rounded: "{rounded.control}"
    padding: "0.6rem 1.1rem"
  input-field:
    backgroundColor: "{colors.card-paper}"
    textColor: "{colors.navy-ink}"
    rounded: "{rounded.control}"
    padding: "0.6rem 0.85rem"
  chip-ipc:
    backgroundColor: "transparent"
    textColor: "{colors.ipc-ochre}"
    rounded: "{rounded.chip}"
    padding: "0.12em 0.42em"
  chip-bns:
    backgroundColor: "{colors.bns-petrol-tint}"
    textColor: "{colors.bns-petrol}"
    rounded: "{rounded.chip}"
    padding: "0.12em 0.42em"
  plate-bns:
    backgroundColor: "{colors.bns-petrol}"
    textColor: "{colors.card-paper}"
    rounded: "{rounded.small}"
    padding: "0.32rem 0.55rem"
  plate-ipc:
    backgroundColor: "transparent"
    textColor: "{colors.ipc-ochre}"
    rounded: "{rounded.small}"
    padding: "0.32rem 0.55rem"
  status-caution:
    backgroundColor: "{colors.caution-tint}"
    textColor: "{colors.navy-ink}"
    rounded: "{rounded.control}"
    padding: "0.55rem 0.75rem"
  status-notice:
    backgroundColor: "{colors.notice-tint}"
    textColor: "{colors.navy-ink}"
    rounded: "{rounded.control}"
    padding: "0.55rem 0.75rem"
  status-error:
    backgroundColor: "{colors.error-tint}"
    textColor: "{colors.navy-ink}"
    rounded: "{rounded.control}"
    padding: "0.55rem 0.75rem"
  evidence-popover:
    backgroundColor: "{colors.card-paper}"
    textColor: "{colors.navy-ink}"
    rounded: "{rounded.popover}"
    padding: "1.1rem 1.2rem 1rem"
    width: "min(26rem, calc(100vw - 2rem))"
  result-action:
    backgroundColor: "transparent"
    textColor: "{colors.slate-ink}"
    rounded: "{rounded.small}"
    padding: "0.35rem 0.5rem"
  result-action-hover:
    textColor: "{colors.navy-ink}"
  sidebar:
    backgroundColor: "{colors.navy-field}"
    textColor: "{colors.on-field}"
    width: "15rem"
    padding: "1.3rem 0.9rem"
  sidebar-item-current:
    backgroundColor: "{colors.on-field}"
    textColor: "{colors.navy-field}"
    rounded: "{rounded.control}"
    padding: "0.55rem 0.7rem"
  feature-card:
    backgroundColor: "{colors.card-paper}"
    textColor: "{colors.navy-ink}"
    rounded: "{rounded.card}"
    padding: "clamp(1.1rem, 2.2vw, 1.5rem)"
---

# Design System: LexBridge

<!-- Source of truth: docs/design/directions/d/ (style.css tokens, landing.html, app.html, d.js).
     Shared mechanics: docs/design/directions/shared/lb-base.css. Light mode is the reference;
     the dark tokens in d/style.css exist but are not yet polished and are not documented here. -->

## Overview

**Creative North Star: "The Annotated Section"**

LexBridge is a working tool for lawyers and judges who must read old precedent under a new code. The system treats the **section number** as the protagonist: set huge on a navy field in the hero, then quietly carried as an IPC → BNS badge on every result, answer and mapping line. Everything else is paper and ink: a crisp, cool off-white page, navy text, fine grey rules, and serif reading text that is allowed to be generous because that is where the work happens.

Two registers share one palette. The **landing** is bold: heavy Albert Sans headlines, a navy field, a tracing-paper slider that renumbers 302 → 103(1). The **app** is restrained and dense: a navy sidebar, a compact ruled page header, numbered result rows with hairlines (a law report index, not a card grid), and one modest type scale. Marginal notes borrowed from a bare act sit beside landing sections and cite, rather than label.

The system is honest by construction: every state carries a word, a shape and a level; IPC and BNS are never told apart by colour alone; nothing animates inside reading text; and every number on screen is real project data.

**Key Characteristics:**
- Fresh paper (#f6f7f6) and navy ink (#102043); brass only as a fine accent.
- IPC = ochre, outlined. BNS = petrol, filled. Code label always shown.
- Section numbers are the hero on the landing and a badge everywhere else.
- Dense, ruled result index in the app; generous Literata for legal text.
- One authored motion moment per surface; full reduced-motion fallbacks.

### Motion

- **Easing:** `cubic-bezier(0.16, 1, 0.3, 1)` (exponential ease-out) for movement; `ease-out` for colour.
- **Durations:** colour and background 150–180ms; small transforms (icon nudge, underline, grip scale) 220–260ms; card lift and tilt 320ms; tracing numbers 420ms; evidence bars 700ms; the tracing hero's one-time play 1600ms after a 700ms delay; consistency dots stagger 22ms each.
- **Where motion is allowed:** only to explain a change of state or relationship (renumbering, a sheet sliding over, a slider reveal, an evidence visual playing once per open). Reading text never moves; nothing fades in on scroll.
- **Reduced motion:** a global rule cuts every animation and transition to 1ms with no delay; tilt is disabled; the tracing hero shows its mapped end state; evidence visuals show their final state; the section box swaps results in place.

## Colors

A cool, nearly colourless paper with navy ink, one warm/cool pair reserved for the two codes, and a four-level status vocabulary.

### Primary
- **Navy Ink** (navy-ink): all text and headings, primary buttons, the 2px rule under the results line, the translation-slider divider and handle, the current sidebar item's text. It is the brand colour; nothing else is allowed to read as navy.
- **Navy Field** (navy-field) / **Raised Field** (navy-field-raised): the landing hero and close band, and the app sidebar. Raised Field is the IPC page in the tracing slider, sidebar hover, and quiet-button hover on the field.

### Secondary: the two codes
- **IPC Ochre** (ipc-ochre) with **Ochre Tint** (ipc-ochre-tint): every IPC reference. Always **outlined** (1px or 1.5px ochre border, transparent fill). 6.2:1 on card paper.
- **BNS Petrol** (bns-petrol) with **Petrol Tint** (bns-petrol-tint): every BNS reference. Always **filled** (tint behind a chip, solid petrol behind a plate with card-paper text). 7.5:1 on card paper, and hue-distinct from Navy Ink (2.09:1 against it) so a BNS badge never reads as a link or heading.
- **Field Ochre** (field-ochre) / **Field Petrol** (field-petrol): the same two codes lifted for the navy field (the giant 302 and 103(1), the hero number row, the tracing range). 8.5:1 and 8.2:1 on Raised Field.

### Tertiary: status levels
- **Caution Amber** (caution-amber), **Caution Ink** (caution-ink), **Caution Tint** (caution-tint): Caution level. Collisions, unverified citations, declined answers. Border in amber, fill in tint, the "!" mark solid amber with dark text.
- **Notice** (notice-ink on notice-tint): Notice level. Translated query, cached answer, "not in this tool". A tinted line inline with the content.
- **Info** (info-ink): Info level. A quiet muted text line with no box.
- **Error Oxblood** (error-oxblood) on **Error Tint** (error-tint): Error level, with a retry action.
- **OK Green** (ok-green): the positive mark on "Citations checked" (tick icon; line tinted 8% green, border 35% green).
- **Focus Blue** (focus-blue): every focus ring on paper. **Field Focus** (field-focus) on the navy field.

### Neutral
- **Fresh Paper** (fresh-paper): the page.
- **Card Paper** (card-paper): cards, inputs, popovers, the statute panels.
- **Shade Paper** (shade-paper): hover fills, the notice tint, tracks, segmented-control ground.
- **Hairline** (hairline): every 1px rule, card border and divider.
- **Slate Ink** (slate-ink): secondary text, meta lines, result counters, ledes. 7.3:1 on the page.
- **Faint Grey** (faint-grey): decorative only: meter-step outlines, arrows between chips, chart fills.
- **On Field** (on-field) / **On Field Muted** (on-field-muted): text on the navy field (14.4:1 and 9.9:1). The muted tone is tinted from the navy hue, never a neutral grey.
- **Field Sheet** (field-sheet): the translucent-looking BNS sheet that slides over the IPC page in the tracing hero.
- **Caution On** (caution-on): the dark text inside a solid amber "!" mark.
- **Brass Accent** (brass-accent): the 2px rule above a marginal note, the text-selection tint, matched-term highlight (26% mix) and the trap-question ring. Never a fill, border or hover state on a component.

### Named Rules
**The Two Codes Rule.** IPC is ochre and outlined; BNS is petrol and filled; the words "IPC" and "BNS" are always printed. Shape and label carry the meaning; colour only confirms it.

**The Brand Navy Rule.** Navy belongs to text, headings and primary actions. No status, code or data colour may be a navy or blue that competes with it.

**The Faint Grey Rule.** Faint Grey (3:1) is never used for text. Anything a reader needs is Slate Ink or darker.

**The Fine Brass Rule.** Brass appears as a hairline or a tint, never as a border-plus-fill highlight. A hover never turns anything gold.

## Typography

**Display and Interface Font:** Albert Sans (fallback Segoe UI, sans-serif)
**Reading Font:** Literata (fallback Georgia, serif)

The system has **three roles carried by two families**: Display (Albert Sans, 800, tight tracking), Interface (Albert Sans, 400–700) and Reading (Literata). Both are self-hosted from `docs/design/directions/shared/fonts.css`.

**Character:** a confident, slightly condensed-feeling grotesque that sets numbers beautifully, paired with a contemporary book serif built for long reading on screen.

### Hierarchy
- **Display Number** (800, clamp(5.5rem, 16vw, 12.5rem), 0.85, -0.04em, lining tabular figures): the giant section number in the tracing hero. Once per page. The IPC/BNS number row above it is 700, clamp(1.08rem, 1.8vw, 1.625rem).
- **Display Hero** (800, clamp(2.3rem, 4.8vw, 4rem), 1.02, -0.03em): the landing h1, max 17ch.
- **Headline Section** (800, clamp(2rem, 3.8vw, 3.1rem), 1.04, -0.03em): landing section h2s and the close band, max 20–22ch.
- **Title Page** (800, 1.625rem / 26px, 1.15): app page titles.
- **Title Block** (700, 1.19rem / 19px, 1.3): app block headings ("Judgments this answer used") and landing card titles (at 800).
- **Body Landing** (400, 17px, 1.6): landing prose. Ledes switch to Literata 1.1rem / 1.65 in Slate Ink, max 60ch.
- **Body UI** (400, 0.94rem / 15px, 1.5): the app's interface text, popovers at 0.92rem / 1.55.
- **Reading** (400, 1.095rem / 17.5px, 1.7, max 68ch): answers, statute text, the question. Snippets 1.04rem / 1.7.
- **Reading Title** (600, 1.08rem, 1.35): case names in result rows, sources and case lists.
- **Reading Showcase** (400, clamp(1.15rem, 1.8vw, 1.38rem), 1.75): the landing lens only, where statute text is the exhibit.
- **Control** (700, 1rem, 1.2): landing buttons and the app search and look-up fields.
- **Wordmark** (800, 1.35rem, -0.03em): "LexBridge" in the landing header and the "481" scope figure; the app sidebar wordmark is 1.2rem.
- **Label** (600, 0.845rem / 13.5px): meta lines, result actions, info triggers, segmented controls, marginal notes (0.82rem).
- **Fine** (400, 0.78rem / 12.5px): axis labels, matched terms, case meta. The code label inside a chip never drops below 0.7rem.

### Named Rules
**The Earned Size Rule.** Display sizes appear only in the landing hero, the giant section number, landing section headings and the close. Inside the app nothing exceeds the 26px page title.

**The Reading Serif Rule.** Anything a lawyer reads as law or precedent (statute, judgment snippet, answer, case name) is Literata at 1.04–1.1rem with line height 1.65–1.7. Interface chrome is never Literata.

**The Numbers Align Rule.** Section numbers, years and counts use lining tabular figures.

## Layout

- **Landing:** a single centred column, max 78rem, side gutter clamp(1rem, 4vw, 3rem). Content sections sit in a two-column row: a marginal-note column (minmax(8rem, 11rem)) and the content, gap clamp(1.2rem, 3vw, 2.8rem). Sections are separated by clamp(4rem, 8vw, 6.5rem). Feature cards are a 2×2 grid; inside each card, caption and preview sit side by side (0.85fr / 1.25fr).
- **App:** a 15rem sticky navy sidebar plus a work area with padding clamp(1.2rem, 3vw, 2.4rem) clamp(1rem, 4vw, 3.2rem), content max 58rem. Density is high: result rows are separated by hairlines, not gaps.
- **Rhythm:** tight groups (0.35–0.5rem inside a component), snug separation (0.9–1.1rem between components), block separation (1.4–2.2rem before a new block heading). More space above a heading than below it.
- **Breakpoint: 880px.** Below it: marginal notes are hidden (they must never turn into labels above headings), all grids go to one column, the sidebar becomes a top bar with a horizontally scrolling nav row and a compact "481" scope button, result rows drop the meter under the title. Below 640px, evidence popovers become bottom sheets.

## Elevation & Depth

Mostly flat paper with hairline borders; shadows are soft, offset downward and used to separate a surface from its ground, never as decoration or glow.

### Shadow Vocabulary
- **Resting** (`0 1px 2px rgb(16 32 67 / 0.06), 0 6px 16px -10px rgb(16 32 67 / 0.22)`): landing cards, the lens and translation stages.
- **Raised** (`0 2px 4px rgb(16 32 67 / 0.06), 0 18px 32px -18px rgb(16 32 67 / 0.32)`): a hovered feature card; evidence popovers.
- **On field** (`0 30px 60px -36px rgb(0 0 0 / 0.7)` for the tracing stage; `0 24px 48px -30px rgb(0 0 0 / 0.65)` for the section-box result): paper or panels sitting on navy.
- **Sheet** (`18px 0 30px -22px rgb(0 0 0 / 0.7)`): the BNS sheet's leading edge in the tracing slider.
- **Handle** (`0 4px 12px -4px rgb(16 32 67 / 0.5)`): the translation-slider grip; tightens while dragging.

### Named Rules
**The Flat-At-Rest Rule.** App surfaces are flat with hairlines. Shadow is reserved for things that float (popovers) or for the landing's showcase surfaces.

## Shapes

Gently rounded and consistent: chips 4px, plates, result actions and small marks 6px, controls/inputs/status lines/app panels 8px, popovers 10px, landing cards and stages 12px, pills (999px) for landing buttons, example-number buttons, tags and the round slider grip. Borders are 1px Hairline; emphasis borders are 1.5px (inputs, outlined IPC plates and key-section marks) or 2px (Navy rule under the results line, brass rule above marginal notes). There are no one-sided accent bars on rounded boxes.

## Components

### Buttons
- **Primary:** navy pill on the landing (0.75rem 1.35rem, 700, 1rem); 8px-radius in the app (0.6rem 1.1rem, 15px). Hover mixes 14% brass into the navy.
- **Quiet:** transparent with a 1.5px navy border; hover fills Shade Paper. On the navy field the colours invert (On Field fill, navy text; quiet border On Field at 45%).
- **Focus:** 2px Focus Blue ring, 3px offset (Field Focus on navy).

### Result actions (Client summary, Add to case file, Compare)
- Quiet text buttons with a 16px stroke icon: Slate Ink, Label size, 6px radius, no border.
- Hover / focus: text to Navy Ink, a 5% navy tint, a 1px underline that grows from the left (260ms), and the icon nudges 2px right (220ms). Active: 9% tint. Identical for all three.

### Chips, badges and plates
- **Reference chip:** code label (0.74em, min 0.7rem, 600) plus number. IPC: ochre text, 1px ochre border at 55%, transparent. BNS: petrol text on Petrol Tint, border petrol at 30%.
- **Mapping badge:** `IPC 302 → BNS 103(1)`; arrow in Faint Grey; a "changed" flag (min 0.72rem, 600) in Caution Ink when the text changed.
- **Plate:** the large paired form used in the translation note and mapping line. BNS half solid petrol with card-paper text; IPC half outlined in 1.5px ochre. 6px outer radius, 800 weight, tabular figures.

### Status lines
- One component, four levels plus OK, each with a word: **Caution** (amber border, Caution Tint), **Notice** (hairline border, Notice tint), **Info** (no box, Slate Ink text), **Error** (oxblood border at 55%, Error Tint), **OK** (green border at 45%, 9% green fill, tick icon). 8px radius, 0.55rem 0.75rem padding.
- The translation note and the collision warning are larger Notice and Caution blocks (0.65–0.9rem padding); the collision uses a full 1px amber border, never a side stripe.

### Evidence popovers
- Trigger: a text button with a leading ⓘ icon and words, dotted underline, Label size. Never icon-only, never hover-only.
- Panel: Card Paper, 1px Hairline, 10px radius, Raised shadow, width min(26rem, 100vw − 2rem), body 0.92rem / 1.55, title 15px 700. Close button top right; Esc closes and returns focus. Below 640px it is a fixed bottom sheet.
- Content order: claim, small visual, numbers, caveat (600, same size), then "Method notes →", an ordinary underlined link.

### Sliders
- **Tracing paper (landing hero):** IPC page under, BNS sheet over, revealed with `clip-path: inset()` driven by a native range input (accent Field Petrol) and pointer position over the stage. Plays once after 700ms (1600ms, cubic ease-out); reduced motion shows the mapped end state.
- **Translation before/after:** Removed (see `docs/design/preview-inventory.md`, L9). Was: two full-width, fixed-size panes stacked in one grid cell; the "on" pane is revealed with `clip-path`, so nothing reflows. Only the divider moves it (pointer capture, rAF updates, mouse and touch). The divider is `role="slider"` with arrow keys (2%, Shift 10%), Page Up/Down, Home/End, `aria-valuenow` and `aria-valuetext`; a 2.25rem round navy grip with a ‹› icon, a 44px hit area, grab/grabbing cursors, scale 1.08 on hover and 0.96 while dragging.
- **Law change:** a native range (accent BNS Petrol) that flips removed and added words in reading order.

### Lens
- Removed (see `docs/design/preview-inventory.md`, L8); the landing shows the real IPC 304 → BNS 105 redline instead.
- Was: IPC 304 text with BNS 105 wording revealed inside a 62px-radius circle that follows the pointer (1.5px navy ring, 6px navy centre dot, cursor hidden). A "Show BNS 105 wording" toggle gives the full swap for keyboard and touch. Removed words: ochre with a soft underline. Added words: petrol on Petrol Tint, 600.

### Sidebar
- 15rem, Navy Field, sticky full height. Wordmark (800, 1.2rem). Nav items: 15px 600, 8px radius, 0.55rem 0.7rem; hover Raised Field; current item filled On Field with navy text and `aria-current="page"`. A hairline separator, then disabled items in On Field Muted. Foot: the "481" scope button (opens the scope popover), a How it works link, the user line.

### Page header
- Title Page h1 left, one-line description right in Slate Ink, a 1px Hairline beneath (0.7rem padding, 1.2rem margin). No eyebrow, no icon.

### Result rows
- An ordered, numbered index: counter in Slate Ink (800, 15px) in a 1.8rem column; case name in Reading Title; match meter (three 0.5rem steps plus the word) right-aligned; meta line in Label Slate Ink; mapping badges; Literata snippet (1.04rem / 1.7, max 68ch) with matched terms tinted brass; "Matched on" fine line; result actions. Rows separated by a 1px Hairline; the list starts under a 2px navy rule.

### Feature cards (landing)
- Removed (see `docs/design/preview-inventory.md`, L10).
- Was: Card Paper, 1px Hairline, 12px radius, Resting shadow. Hover / focus-within: lift 3px, Raised shadow, and the preview text steps from Slate Ink to Navy Ink while its divider takes the state colour. A tilt of at most about 1.5° follows the mouse (off for touch and reduced motion). No gold border, no fill change.

### Section-number box (landing)
- On the navy field: a Title Page heading, a visible label, a large number field (Card Paper, 800, 1.625rem), a hint naming the coverage, example-number pills. The answer lands on a Card Paper panel (12px radius, min-height 10.5rem so the page never jumps): a Caution collision line with a "!" mark when both codes use the number, then one row per code (chip, Literata title, a link "IPC n → BNS m · Open in IPC ↔ BNS"). Results are announced through a polite live region.

### Marginal notes (landing)
- Beside each section: a 2px brass rule above, a bold reference ("IPC 304 → BNS 105") and a short Slate Ink gloss at 0.82rem. They cite; they never label. Hidden below 880px.

## Do's and Don'ts

### Do:
- **Do** print "IPC" and "BNS" on every section reference, with IPC outlined in ochre and BNS filled in petrol.
- **Do** keep Navy Ink (#102043) for text, headings and primary actions only.
- **Do** set legal text (statute, snippet, answer, case names) in Literata at 1.04–1.1rem with 1.65–1.7 line height and a 68ch measure.
- **Do** give every state a word, a shape or icon, and a level (Caution, Notice, Info, Error, OK).
- **Do** use hairlines and numbered rows for dense lists; reserve cards for the landing's showcase surfaces.
- **Do** show focus with a 2px Focus Blue ring, and make every slider, toggle and popover work by keyboard.
- **Do** use only real project data in every visual.

### Don't:
- **Don't** use a gold or brass border, fill or glow as a hover state.
- **Don't** put a kicker or eyebrow label above a heading; marginal notes sit beside, and disappear on small screens.
- **Don't** use a one-sided accent bar on a rounded box; use a full border, a tint or a leading icon.
- **Don't** tell IPC and BNS apart by colour alone, and don't use red/green or any navy-like blue for them.
- **Don't** use Faint Grey (#8a909c) for text.
- **Don't** use display sizes inside the app; the 26px page title is the ceiling.
- **Don't** nest cards; previews inside a card are flattened to rules.
- **Don't** animate reading text, fade content in on scroll, or let a slider reflow its content while dragging.
- **Don't** use gradient text, decorative glass, stock photos, gavels, scales or marble.
- **Don't** let a click outside a slider's handle move the slider.
