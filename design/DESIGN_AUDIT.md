# CareCompass AI — Design Consistency and UX Audit

**Scope:** Screen 01 (homepage, `index.html`) and Screen 02 (generative results, `results.html`).
**Baseline:** commit `423a0f0` on `main` (local only, not published).
**Date:** 5 December 2026
**Status:** findings for approval. No UI issue in this report has been fixed.

---

## 1. Summary

The prototype has a strong base. One token file drives most colour, spacing, radius and shadow values. Every action is confirmed by the member before it happens. Every AI answer is labelled as simulated and linked to its sources.

The main gaps are about **consistency between the two screens**, not about either screen on its own:

| Severity | Count | Themes |
|---|---|---|
| Critical | 0 | No issue blocks the core journey or causes harm. |
| High | 4 | The Screen 02 Sign in is a dead link. The two screens have different headers. The comparison table is cramped. "Book" and "request" wording is mixed. |
| Medium | 8 | Cost labels vary. The out-of-network cost explanation is long. Some font sizes, layer orders and colours bypass the tokens. Icon strokes vary. The evidence panel is open by default. Help appears on only one screen. |
| Low | 8 | Header values that intentionally depart from the tokens. A few radii, hero overlays and section spacing values. Focus rings on headings. Footer policy items. Unused draft files. |

Overall effort to fix the High and Medium items is about **2–3 days**.
Sizes: XS ≈ under 1 hour, S ≈ half a day, M ≈ 1 day, L ≈ 2 or more days.

---

## 2. Illustrative cost assumptions (approved figures)

The ₹1,800 out-of-network member cost for Dr. Sarah Thomas (record `PRV-003`) is **illustrative**. It rests on these assumptions:

| # | Assumption | Where it is recorded |
|---|---|---|
| A1 | The **listed consultation fee is ₹4,500**. This figure is synthetic and approved. | `data/mock-rag-response.json` → `PRV-003.costEstimate.listedFee`. Also quoted in the directory source `TOOL-DIR`. |
| A2 | The **whole listed fee is the amount subject to coinsurance**. No allowed-amount reduction, balance billing or facility fee applies. | `costBasis` text |
| A3 | **Coinsurance is 40%**, as stated in the plan's Copayment Schedule. | Source `CIT-CPS-4`; `costEstimate.rate = 0.4` |
| A4 | **The member's deductible has already been met**, so coinsurance applies from the first rupee. | `costEstimate.assumption`; `costBasis` text |
| A5 | **One consultation only.** No tests, procedures or follow-up visits are included. | Not yet stated in the UI (see M2) |
| A6 | The ₹1,300 difference compares the estimate with the **in-network ₹500 copayment**: ₹1,800 − ₹500. | `scripts/results.js` → `costExtra()` |

Calculation: 40% × ₹4,500 = **₹1,800**. ₹1,800 − ₹500 = **₹1,300** more than the in-network copayment.

When the data loads, `validateData()` checks that rate × listed fee equals the amount shown, and reports an error if it does not. The homepage trust card labels these figures "Illustrative estimates".

---

## 3. Design consistency findings

| ID | Severity | Finding | Where | Recommendation | Effort |
|---|---|---|---|---|---|
| **H1** | High | **Sign in on Screen 02 is a dead link** (`href="#"`). Screen 01 now explains that sign-in isn't available, so the two screens behave differently. | `results.html:51` | Reuse the Screen 01 Sign in button and its "not available in this prototype" note. | XS |
| **H2** | High | **The two screens use different headers.** Screen 01 has the floating header with Find care, Benefits, Appointments and Help, and a primary Sign in button. Screen 02 has a compact app header with no main navigation, a secondary Sign in, a "Simulated prototype" badge and a different brand size. From Screen 02 the only way to the other sections is the logo. | `index.html` header; `results.html` `.app-header`; `styles/header-float.css`; `styles/results.css` | **Decision needed.** A compact header for the working screen is a fair exception. Even so, align the brand size and Sign in style, and add a lightweight way to reach Find care, Benefits and Help (a menu or links in the sidebar). | M |
| **M3** | Medium | **Some font sizes aren't on the type scale.** `1.25rem` appears 7× in results.css (block titles, benefit values, date chips). `1.125rem` appears 3×, duplicating `--text-card-heading`. The nav link uses `1.0625rem` (17px). The Sign in note uses `0.9375rem` (15px). | `styles/results.css:290,305,419`; `styles/components.css` (`.site-nav__link`); `styles/header-float.css` | Add `--text-title: 1.25rem` and point existing rules at tokens. Decide whether 17px nav text is a deliberate exception and record it. | S |
| **M4** | Medium | **Layer order (z-index) bypasses the token scale.** Off-canvas panels use `300` and the scrim uses `250`, while the tokens define `--z-menu: 200` and `--z-dialog: 900`. Layering works today but is fragile. | `styles/results.css:780,792,803` | Add `--z-panel` and `--z-scrim` tokens, or map to existing ones. | XS |
| **M5** | Medium | **Overlay and focus colours are raw values.** The modal backdrop is `rgba(15,23,42,.48)` in two files, while the app scrim uses `.4`. The focus halo `rgba(43,123,230,.28)` is also raw. | `styles/components.css:202,582`; `styles/results.css:599,780` | Add `--color-scrim` and `--shadow-focus` tokens. Use one scrim strength. | XS |
| **M6** | Medium | **Icon strokes and sizes vary.** Screen 01 uses 7 stroke widths (1.8, 1.9, 2, 2.2, 2.4, 2.6, 5) and 10 icon sizes from 16 to 30px. Screen 02 uses 4 stroke widths (1.8, 1.9, 2, 2.2). | `index.html`; `results.html`; `scripts/results.js` (`icon()`) | Define icon tokens: 16, 20 and 24px; stroke 1.8 for UI icons and 2.2 for small arrows and chevrons. Treat illustration marks (such as the 5px brand stroke) as exceptions. | S |
| **L1** | Low | **The floating header uses values that aren't tokens.** Its radius is `1.625rem` (26px, between `--radius-xl` 24px and the reference). The transition is `300ms` (between `--duration-base` 200 and `--duration-slow` 360). Heights are `4.875rem` and `4.25rem`, the width is `clamp(min(66rem,100vw−3rem),78vw,92.5rem)`, and `scroll-padding-top` is `6.75rem`. | `styles/header-float.css` | **These are intentional; keep them.** Name them, for example `--radius-2xl` and `--duration-nav`, or record them as approved exceptions so they aren't "fixed" by accident. | XS |
| **L2** | Low | **Two radii aren't on the scale:** `2px` (a small indicator) and `calc(var(--radius-sm) - 3px)` (an inner radius that follows its parent). | `styles/components.css`; `styles/results.css` | The inner radius is correct by design; document it. Map the 2px radius to `--radius-xs` or keep it as a hairline exception. | XS |
| **L3** | Low | **The hero uses 24 raw `rgba()` overlays and accent `#46b8f2`.** These are photo treatments that were approved with the hero. | `styles/home.css` | **Intentional; keep them.** Record them as hero-only exceptions. | XS |
| **L6** | Low | **Homepage section padding uses 5 fluid `clamp()` values** that aren't on the spacing scale (for example `clamp(4rem, 8vw, 7rem)`). There are also 2–3px optical nudges in home.css and results.css. | `styles/home.css` (`.home-section*`); `styles/results.css` | Add 2–3 fluid section-spacing tokens (`--space-section-sm/md/lg`). Keep the nudges as documented exceptions. | XS |
| **L7** | Low | **Draft files are committed but nothing links to them:** `cardiologist-cards.html`, `home-v2.html`, `styles/home-sections.css`, `design/screen-01-home.html`. Reviewers may open the wrong version. | project root; `styles/`; `design/` | After your confirmation, move them to `archive/` or remove them. | XS |

**Consistent and working well:** component spacing (tokens, apart from L6), shadows (every elevation uses the `--shadow-*` tokens; focus rings are built from the focus colour token), font weights (only tokens), button hierarchy within each screen, card anatomy, and the date and time chips.

---

## 4. UX findings (journey review)

**Journey reviewed:** homepage → natural-language search → AI answer → provider discovery → comparison → choosing a time → review → confirmation → simulated success.

| ID | Severity | Heuristic / topic | Finding | Recommendation | Effort |
|---|---|---|---|---|---|
| **H3** | High | Flexibility, aesthetic design, mobile usability | **The comparison table is cramped.** At 1440px with the evidence panel open, doctor names wrap to 3 lines and the Book column needs horizontal scrolling. At 390px names wrap one word per line. | Collapse the evidence panel while the table is shown, or let the table use the full width. Keep name and specialty on separate lines with a minimum column width. On mobile, use a stacked comparison layout. | M |
| **H4** | High | Consistency and standards, error prevention, healthcare clarity | **"Book" and "request" are mixed.** The card says "Book appointment". The drawer says "Review booking" and then "Confirm booking request". Success says "Simulated booking request confirmed", while the homepage talks about an "appointment request". "Book" and "confirmed" suggest an appointment exists. | Use "Request appointment", "Review request" and "Send request". Title the success state "Request ready (simulated)" or similar, so it never implies a confirmed booking. | S |
| **M1** | Medium | Consistency, healthcare clarity | **The cost label changes from view to view:** "Est. cost" (card, table), "Estimated cost" (drawer), "Estimated member cost" (review, success), "Estimated copayment" (benefit card), "Est. copay" (homepage illustration). | Use one term, "Estimated cost to you", and show the basis on a second line (copayment or coinsurance). | S |
| **M2** | Medium | Cognitive load, uncertainty communication | **The out-of-network explanation is one long string:** "₹1,800 · Illustrative estimate: 40% coinsurance on a ₹4,500 listed fee, deductible assumed met". Assumption A5 isn't stated. | Show the amount, then a short line such as "Estimate, out of network", then a "How we estimated this" disclosure that lists assumptions A1–A5. | S |
| **M7** | Medium | Aesthetic and minimalist design, cognitive load | **The evidence panel opens by default on desktop.** At 1440px this squeezes results into two columns and pushes the main task aside. | Keep the panel closed by default and open it when a citation is selected; open by default only at 1600px and above. | S |
| **M8** | Medium | Help and documentation; WCAG 3.2.6 Consistent Help | **Help appears on only one screen.** The Screen 01 header and footer have Help and Support; Screen 02 has neither. This isn't strictly a 3.2.6 failure, which only applies when help is repeated across pages, but members lose help exactly when they are making decisions. | Add a Help entry in the same place on Screen 02 (header or sidebar). | XS |
| **L4** | Low | Visibility of status, focus appearance | **Headings show a heavy focus outline when focus moves to them.** After a step change, focus moves to the review and success headings and the outline appears around them. Headless Edge always shows this; real browsers may not after a mouse click. | Check in a real browser. If the outline shows after a click, use a lighter ring for headings that receive focus from script. | XS |
| **L5** | Low | Consistency | **Footer policy items may look like links.** "Accessibility", "Privacy", "Terms" and "Cookie settings" are plain text and the note "Policy pages are not part of this prototype" sits beside them. | Use the same "Unavailable" tag as other items, or one line of text. | XS |

### Strengths to keep (the case for senior UX work)

- **Human confirmation before acting.** There is a two-step review then confirm. Nothing is sent until the member confirms, and the booking reference is clearly simulated.
- **AI transparency.** The detected intent is shown with its steps ("5 of 5 steps complete"), "Simulated" labels appear throughout, and every claim cites its source with the document, page and effective date.
- **Source credibility.** Plan documents are kept apart from live tool results ("Live-data lookups, not policy"), and citations are numbered and linked both ways.
- **Uncertainty and failure states.** Partial results, a failed tool call with retry, unsupported requests and empty results are all designed (covered by existing automated checks).
- **Error prevention.** A full day is disabled, "Review booking" stays disabled until a time is chosen, and a selected time survives a change of date.
- **User control.** Clear and Back are available, Previous/Next move between doctors, the drawer closes with focus returned, New search is offered, and cancelling keeps the selected time.
- **Healthcare clarity.** Network status uses an icon as well as colour. The referral requirement is repeated at decision points, and the emergency number 112 is in the footer.

---

## 5. Accessibility findings (WCAG 2.2 AA)

| Criterion | Result | Evidence |
|---|---|---|
| 1.4.3 Contrast (minimum) | **Pass where measured.** | Floating header text 17.85:1. White on the primary Sign in 6.38:1. Unavailable items 7.58:1. The primary token is documented at 6.4:1. Earlier phase: the Closest tag was fixed from 3.72:1. |
| 1.4.10 Reflow | **Mostly pass; table scrolls sideways.** | No page-level horizontal scroll at 320–1920px. The comparison table scrolls inside its own region, which the data-table exception allows; see H3 for usability. |
| 2.1.1 Keyboard; 2.1.2 No keyboard trap | **Pass where tested.** | Dropdowns respond to Escape and arrow keys. The drawer opens modally and returns focus to its trigger (automated check). |
| 2.4.3 Focus order; 2.4.7 Focus visible | **Pass, with a note.** | Focus moves to the review and success headings in order. See L4 about the heavy outline. |
| 2.4.11 Focus not obscured (minimum) | **Pass for anchors and page focus.** | `scroll-padding-top` clears the floating header (heading at 107px, header bottom at 90px). Not yet tested inside the mobile bottom sheet with its sticky footer. |
| 2.5.8 Target size (minimum) | **Pass in default views.** | No interactive target under 24×24px on either screen at 1440 or 390px. Open-drawer states are not yet scanned. |
| 3.2.6 Consistent help | **Note.** | See M8. |
| 3.3.x Input assistance | **Pass where tested.** | An empty search returns focus to the field. Review booking is disabled with an explanation ("No time selected"). |
| 4.1.2 Name, role, value | **Pass where inspected.** | `aria-expanded` and `aria-controls` on disclosures; labelled icon buttons; `aria-sort` on table headers. |
| 2.3.3 / reduced motion | **Pass.** | Durations drop to zero under `prefers-reduced-motion`. |

**I'm not claiming WCAG conformance.** The screen reader, zoom and text-spacing tests in §8 are still pending.

---

## 6. Component inventory

| Component | Screen | Files | Notes |
|---|---|---|---|
| Floating site header + nav dropdowns | 01 | `index.html`, `styles/components.css`, `styles/header-float.css`, `scripts/home.js`, `scripts/header-float.js` | Disclosure pattern; transparent and floating states. |
| Sign in note (prototype notice) | 01 | same as above | Not yet on Screen 02 (H1). |
| Mobile menu | 01 | `styles/home.css` (≤1090px) | |
| Hero + search composer | 01 | `styles/home.css` | Approved; hero colour values are an exception (L3). |
| Action card, ask card, step card, trust card | 01 | `styles/home.css` | |
| Footer + "Unavailable" tag | 01 | `styles/home.css` | |
| App header, sidebar, evidence panel | 02 | `results.html`, `styles/results.css` | Off-canvas below 1280px and 960px. |
| Chat composer | 02 | `styles/results.css` | Same family as the hero composer. |
| Intent chip, activity log | 02 | `scripts/results.js` | |
| Answer with citations, citation chip | 02 | `scripts/results.js`, `styles/results.css` | |
| Benefit card | 02 | same | |
| Provider card (Soonest / Closest tags) | 02 | same | |
| Comparison table (sortable, grouped) | 02 | same | H3. |
| Segmented control (Cards / Table) | 02 | same | |
| Badges (network, distance, simulated) | 01/02 | `styles/components.css` | |
| Appointment drawer / mobile bottom sheet | 02 | same | Date chips, time slots, selection summary. |
| Booking review, simulated success | 02 | same | H4. |
| Buttons (primary, secondary, ghost, pill-light, icon) | 01/02 | `styles/components.css` | Clear hierarchy. |

---

## 7. Design token inconsistencies (summary)

| Token family | Status | Off-token values |
|---|---|---|
| Colour | Mostly tokens | Scrim ×3 (two strengths), focus halo; hero overlays (exception) |
| Typography size | Mostly tokens | 1.25rem ×7, 1.125rem ×3, 1.0625rem ×2, 0.9375rem, 1rem (narrow header) |
| Font weight | Tokens only | — |
| Spacing | Mostly tokens | 5 fluid section `clamp()` values; 2–3px nudges (L6) |
| Radius | Mostly tokens | 26px header (exception), 2px, inner calc (by design), 50% circles (fine) |
| Shadow | Tokens only | Transparent "zero" shadow used only for the header transition (fine) |
| Motion | Mostly tokens | Header 300ms (exception); 4s and 6s decorative loops |
| Layer order (z-index) | Partly tokens | 250, 300 in results.css |
| Icon | **No tokens** | 7 stroke widths, 10 sizes (M6) |

---

## 8. Tests

### Performed (headless Microsoft Edge)

- Floating header at 1920, 1440, 1280, 1100, 1024, 768, 390 and 320px: transparent and floating states, near the footer, back to the top, refresh at `#trust`, no overflow or clipping.
- Keyboard and dismissal for dropdowns and the Sign in note. Dropdown layering. Start a search focuses the search box.
- Contrast of the floating header colours, calculated from the token colour values.
- Target size (24px) for both screens at 1440 and 390px, default views.
- Screen 02 automated checks (`assert`, `assert2`): cards, table, sorting, compare, evidence, partial/failure/retry, unsupported requests, empty results, an injected-script (XSS) check, the drawer, review, confirm, simulated success and cancel.
- Cost consistency: ₹1,800 / ₹1,300 / ₹4,500 checked across cards, table, drawer, review and the homepage illustration.
- Screenshots: 13 for Screen 01 in `design/reviews/screen-01/` and 14 for Screen 02 in `design/reviews/screen-02/`.

### Still pending

- Screen reader passes (NVDA + Edge/Firefox, VoiceOver iOS) across the whole journey.
- Zoom to 200% and 400%, and text-spacing overrides (WCAG 1.4.4, 1.4.10, 1.4.12).
- Real-browser checks of the header transition, focus rings after mouse use (L4) and iOS safe-area spacing.
- Target size and focus-obscured checks with the drawer and bottom sheet open.
- Windows High Contrast / forced-colours mode.
- Usability sessions with members, for example 5 participants covering finding a doctor, understanding cost and requesting an appointment.

---

## 9. Proposed order of corrections (pending approval)

1. H1, M8, M4, M5, L1–L3 records: quick consistency fixes (about half a day).
2. H4, M1, M2: wording and cost-explanation pass (about 1 day; content only, layout unchanged).
3. H3, M7: table and evidence-panel layout (about 1 day).
4. H2: header alignment across screens. Needs a design decision first.
5. M3, M6: typography and icon tokens (about half a day).
6. L4–L7: polish, spacing tokens and repository tidy-up.
