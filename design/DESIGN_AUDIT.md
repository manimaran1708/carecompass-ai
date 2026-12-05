# CareCompass AI — Design Consistency and UX Audit

**Scope:** Screen 01 (homepage, `index.html`) and Screen 02 (generative results, `results.html`).
**Baseline:** commit `423a0f0` on `main` (local only, not published).
**Date:** 5 December 2026
**Status:** audit approved (sections 1–9, kept as written for the record). The refinement pass that followed is in **sections 10–15**: approved decisions, resolved and deferred findings, test results and screenshots. Awaiting final visual approval.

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
| A2 | The **whole listed fee is the amount subject to coinsurance**. No allowed-amount reduction, balance billing or facility fee applies. | "How we estimated this" disclosure in the drawer and review (`costHow()` in `scripts/results.js`) |
| A3 | **Coinsurance is 40%**, as stated in the plan's Copayment Schedule. | Source `CIT-CPS-4`; `costEstimate.rate = 0.4` |
| A4 | **The member's deductible has already been met**, so coinsurance applies from the first rupee. | `costEstimate.assumption`; "Deductible: Assumed already met" in the disclosure |
| A5 | **One consultation only.** No tests, procedures or follow-up visits are included. | Disclosure note: "A real cost depends on the clinic's actual fee, your deductible and any other services during the visit" |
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

## 9. Proposed order of corrections (as approved; superseded by section 11)

1. H1, M8, M4, M5, L1–L3 records: quick consistency fixes (about half a day).
2. H4, M1, M2: wording and cost-explanation pass (about 1 day; content only, layout unchanged).
3. H3, M7: table and evidence-panel layout (about 1 day).
4. H2: header alignment across screens. Needs a design decision first.
5. M3, M6: typography and icon tokens (about half a day).
6. L4–L7: polish, spacing tokens and repository tidy-up.

---

# Refinement pass (5 December 2026)

## 10. Approved design decisions

| Finding | Decision |
|---|---|
| **H1** | Screen 02 reuses the Screen 01 Sign in behaviour: a primary pill button with the user icon. It opens the same accessible note, "Sign in isn't available in this prototype." There is no authentication. |
| **H2** | **Intentional exception.** Screen 01 is a discovery homepage with the floating marketing header. Screen 02 is a focused task workspace with a compact application header. Both share the brand symbol and wordmark (same SVG, semibold, −0.02em tracking), primary button styling, Sign in behaviour, Help access, a two-weight icon stroke system, hover and focus states, and 44×44px header targets. |
| **H3** | The comparison table adapts to the space it actually has, not to the viewport. Narrow screens default to Cards. On phones the table scrolls sideways with a visible hint. |
| **H4** | Request language throughout. Nothing implies that a healthcare appointment has been booked. |
| **M1** | Cost vocabulary: **In-network copay**, **Estimated member cost**, **Out-of-network estimate**, **Additional estimated cost**. |
| **M2** | A short estimate plus an accessible "How we estimated this" disclosure. |
| **M7** | The evidence panel is docked open by default only when there is room (≥1600px). The member's choice is remembered for the session. Tablet and mobile start collapsed. |
| **M8** | Help is in the Screen 02 header, reusing the existing support content. |
| Deferred | M4 (layer-order tokens) and nonessential Low items. Intentional exceptions stay: the floating header's 26px radius and 300ms motion, and the hero overlays. |

## 11. Resolved findings

| ID | What changed | Files |
|---|---|---|
| **H1** | The Screen 02 Sign in is now `button#sign-in.btn.btn--sm.btn--pill` (primary) with a disclosure note, instead of `href="#"`. Both screens use one shared script, `scripts/header-notes.js`: `aria-expanded`/`aria-controls`, one note open at a time, Escape returns focus, outside click and Tab-out close it. The note styles moved to `components.css` (`.nav-note`) so both screens render the same component. | `results.html`, `index.html`, `scripts/header-notes.js` (new), `scripts/home.js`, `styles/components.css`, `styles/header-float.css` |
| **H2** | Header consistency: 44px targets that never shrink (`flex-shrink: 0`). On phones the wordmark gives way to the logo; Evidence keeps its visible label. Under 900px Help is icon-only with an accessible name, so the "Simulated prototype" badge stays visible. | `styles/results.css` |
| **H3** | The table region is a CSS container (`container: cmp / inline-size`). **Wide (>60rem):** all 8 columns; names, specialties and key values on one line; tags under the name. **Compact (≤60rem, e.g. evidence open at 1440px or tablet):** network, distance and referral move under the doctor's name; the Request action is pinned to the right edge; distance stays sortable from the Sort menu. **Narrow (≤30rem):** sideways scroll with a sticky, slimmer doctor column and a "Scroll sideways to see all columns" hint. The hint is shown only while the table overflows (ResizeObserver) and is linked to the region with `aria-describedby`. The recommended table view falls back to **Cards on screens ≤640px**. Sorting, compare selection, selected and requested states are unchanged. | `scripts/results.js` (`providerTable`, turn `view`), `styles/results.css` |
| **H4** | Request appointment, Review request, Send request, "Simulated request submitted" and "Request reference". The review intro reads "Nothing is sent until you select Send request. This is a simulated request: no appointment will be booked." Success reads "no appointment has been booked and no one was contacted." Screen-reader announcements, the drawer's accessible title and the close button label were updated too. Screen 01: the "Book a visit" card is now "Request a visit", and the illustrations say "Send request". | `scripts/results.js`, `results.html`, `index.html`, `data/mock-rag-response.json` |
| **M1** | Cards label the figure "In-network copay" or "Out-of-network estimate", with "+₹1,300 additional estimated cost". The table header is "Estimated member cost", with the basis and "+₹1,300 additional" under the amount. The drawer, review and success use "Estimated member cost" with the basis underneath. The benefit card is "In-network copay · Per visit". The homepage illustration is "In-network copay". | `scripts/results.js` (`costLabel`, `costValue`), `data/mock-rag-response.json`, `index.html` |
| **M2** | Out of network: amount, then "Out-of-network estimate", then "Additional estimated cost: +₹1,300 vs in-network copay", then a native `<details>` **"How we estimated this"** listing: sample listed fee ₹4,500 · coinsurance 40% (Copayment Schedule, page 4) · deductible assumed already met · estimated member cost ₹1,800 (40% × ₹4,500) · a fictional-data note. It appears in the drawer and in the review. | `scripts/results.js` (`costHow`), `styles/results.css` |
| **M3** | New token `--text-title` (1.25rem). Block titles, benefit values, date chips and tiles, card figures and the mobile drawer name now use tokens. Kept as justified exceptions: the brand wordmark sizes, avatar initials, hero display type, and the 17px Screen 01 nav links. | `styles/tokens.css`, `styles/results.css` |
| **M5** | New token `--color-scrim`, used by the dialog backdrop, drawer backdrop and off-canvas scrim. This also removes the 0.40 vs 0.48 mismatch. | `styles/tokens.css`, `styles/components.css`, `styles/results.css` |
| **M6** | Icon tokens `--icon-sm/md/lg` (16/20/24px) and a two-weight stroke rule: **1.8 for outline icons**, **2.2 for small directional and action glyphs**. The Screen 02 sprite went from four weights to two (25× 1.8, 10× 2.2). Screen 01: menu icon 24px/1.8, Sign in icon 20px, footer arrow 20px, footer info stroke 1.8. A new Help icon follows the rule. **Justified exceptions:** the hero composer search (30px) and submit (26px) icons, the 28px homepage icon tiles, illustration marks (2.4/2.6 strokes) and the brand symbol. | `results.html`, `index.html`, `styles/tokens.css` |
| **M7** | Default: docked open at ≥1600px, closed below; overlay layouts always start closed. The choice is saved in `sessionStorage` (`cc.evidencePanel`) when the member toggles or closes the panel on a docked layout. Citations still open the panel and highlight the source. Safety and uncertainty messages stay in the conversation, not only in the panel: "No source found" badges, partial and failed-tool alerts, the out-of-network alert, the referral warning and the composer disclaimer. | `scripts/results.js` (boot, toggle) |
| **M8** | A Help button in the Screen 02 header opens a note: sourcing intro, "How answers are sourced" (`index.html#trust`), "Requesting an appointment" (`results.html?scenario=schedule_visit`), Help centre and Contact us marked unavailable, and the 112 emergency line. No new pages. | `results.html` |
| **L7** | Four unused drafts moved with `git mv` to `design/archive/`, with a README. Before the move, no live file referenced them. | `design/archive/` |

## 12. Deferred findings

| ID | Reason |
|---|---|
| M4 | Raw z-index values (250, 300) in results.css. Deferred by decision; layering works and was re-checked with the notes open. |
| L1, L3 | Intentional exceptions, kept: the floating header's 26px radius, 300ms motion and fixed heights; the hero overlays. |
| L2, L4, L5, L6 | Nonessential polish: off-scale radii, focus outline weight on script-focused headings, footer policy items, section spacing tokens. |
| Focus halo | `rgba(43,123,230,.28)` in components.css is still a raw value (was part of M5's scope note; not an overlay). |

## 13. Remaining limitations

- No screen reader passes yet (NVDA, VoiceOver). Announcements were checked by reading the code and the regression results, not by listening.
- Headless Edge can't simulate a native Escape on `<dialog>`. Closing the drawer and returning focus is verified through the close button and the existing regression path, not the Escape key itself.
- Browser zoom was approximated with 720px and 320px viewports (about 200% and 400% of 1440/1280px). Real browser zoom, Windows forced colours and iOS safe areas are untested.
- The "How we estimated this" disclosure appears only for the out-of-network doctor; in-network copays are fixed amounts with no estimate to explain.
- `design/archive/home-v2.html` no longer renders as it did, because its stylesheet links point at the old location.
- **No WCAG conformance is claimed.**

## 14. Test results (refinement)

| Area | Result |
|---|---|
| Regression: Screen 02 `assert` (1440px) | Pass. Identical to baseline: cards, evidence round trip, table, sorting, compare, follow-ups, coverage, referral, unsupported, empty, partial, missing evidence, failure and retry, new search, injected-script check. |
| Regression: full request journey `assert2` (1440px and 600px) | Pass. Request appointment → date → time → Review request → Send request → "Simulated request submitted" → closed with focus returned → reopen → cancel keeps the time. Table selected and requested states and the partial-results disabled state are intact. |
| Screen 01 functional | Pass. Shared Sign in note (open, Escape and focus return, outside click, dropdown closes it), dropdown Escape and layering, Start a search, no `href="#"`. |
| Screen 02 header notes | Pass. Help opens with 2 links; Escape closes and returns focus; one note at a time; outside click and Tab-out close. |
| Header targets and overflow (1440, 1024, 768, 390, 320px) | Pass. Every header control is ≥44×44px; no header or page overflow. |
| Table fit | Wide 1440px: 1103px table in a 1103px region. Compact 1440px with evidence open: 703/703; 1024px: 687/687; 768px: 719/719. Phone 390px: scrolls (629/341) with the hint shown. |
| Evidence panel | 1440px default closed; toggled open, it stays open after reload (session); 1024px closed (overlay); 1700px open. |
| Open drawer and review targets (1440px and 390px) | No interactive target under 24×24px (WCAG 2.5.8). |
| "How we estimated this" | A native `<details>` in the drawer and review; it opens on activation and lists the four rows plus the fictional-data note. |
| Reflow and text spacing (720px and 320px, both screens) | No horizontal page overflow and no clipped controls, before and after a WCAG 1.4.12 text-spacing override. |
| Contrast (new text colours) | Additional cost 5.02:1 · disclosure summary 6.09:1 · disclosure note 7.24:1 · hint and basis labels 7.58:1 · out-of-network group row 4.61:1 · Help expanded 5.92:1 · Sign in 6.38:1. |

## 15. Screenshots

- **Audit (before):** `design/reviews/screen-01/`, `design/reviews/screen-02/`
- **Refinement (after):**
  - `design/reviews/refined/screen-01/`: `d-01-hero`, `d-02-floating-sign-in`, `d-03-how-it-works`, `d-04-trust`, `m-01-hero`, `m-02-floating`
  - `design/reviews/refined/screen-02/`: `d-01-cards`, `d-02-table`, `d-03-table-evidence-open`, `d-04-drawer-oon-how-estimated`, `d-05-review`, `d-06-success`, `d-07-help`, `d-08-sign-in`, `m-01-cards`, `m-02-table-scroll-hint`, `m-03-sheet-oon-how-estimated`, `m-04-review`, `m-05-success`, `m-06-help`, `m-07-sign-in`

## 16. Visual review corrections

Scope: the corrections requested in the final visual review. The homepage, floating navigation, drawer, review step and overall direction are unchanged. No new features, dependencies, Figma sync or backend.

### Corrections

| # | Area | Change |
|---|---|---|
| 1 | Search intent: dates | One fictional reference date, **Mon 7 Dec 2026, 8:00 am IST** (`generatedAt`; tool `retrievedAt` and the directory excerpt match). "Today", "Tomorrow" and "In N days" are derived from it. A "this week" request is read as Mon–Sun around the reference date, and a range line states it: "Openings this week (Mon, 7 Dec – Sun, 13 Dec) · as of Mon, 7 Dec, 8:00 am IST". |
| 1 | Search intent: empty range | If no doctor has an opening in the requested week, an info alert reads "No openings this week" and says the next available times are shown. Opening tiles outside the range are labelled "Next available · not this week". |
| 1 | Search intent: insurance | The AI summary leads with the 2 in-network matches and the ₹500 copay. It describes the out-of-network doctor as an alternative that doesn't meet the "accepts my insurance" request and costs more, so it isn't presented as a match. Its group is titled "Out-of-network alternative". |
| 2 | Desktop provider layout | The grid adapts to the count: 1 card is 1 column, and 2 cards are 2 balanced columns. Cards are capped at 26rem (416px) and don't stretch. The out-of-network alternative sits in a compact native `<details>`, collapsed by default. Its summary shows the name and the ₹1,800 estimate. It opens automatically when that doctor has a selection or request, and its state is kept on re-render. Every detail stays one activation away. |
| 3 | Comparison table | Distance and referral appear under the doctor name only in compact layouts, where those columns are hidden. In the wide layout they appear once, in their own columns. The cause was a specificity bug: `.cell-sub` overrode `.cell-compact`. Sorting, compare, sticky columns and the container-query breakpoints are unchanged. |
| 4 | Sorting transparency | "Recommended" is kept because its rule is explicit: doctors who accept your insurance first, then earliest opening, then shortest distance. A note under the toolbar states this rule while Recommended is active and adds "It's a sorting rule, not a medical recommendation." |
| 5 | Mobile | Tighter card spacing at ≤640px: gap, fact padding and the actions row. The "Earliest" flag is now in line inside its time button instead of overlapping the corner. The date strip has a thin scrollbar: 6px, slate-300, still visible and scrollable by touch, wheel and keyboard. The review footer shows cost ("₹500 in-network copay") and referral ("Referral required before the visit") just above Send request. |

**Files:** `data/mock-rag-response.json`, `scripts/results.js`, `styles/results.css`. Only existing tokens are used.

### Test results (headless Microsoft Edge)

| Area | Result |
|---|---|
| Regression `assert` (1440px and 600px) | Pass, 0 errors. Same coverage as section 14. |
| Regression `assert2` (1440px and 600px) | Pass. Groups: "In your network: 2" and "Out-of-network alternative: 1". Request labels in Recommended order: Menon, Rao, Thomas. Earliest flag present. Review rows show the in-network copay and referral. The request reaches "Simulated request submitted". Cancel keeps the selected time. |
| Date range, normal data | Range line shown, no alert, sort note shown. Labels: Menon "Today", Rao "Tomorrow", Thomas "In 4 days". |
| Date range, one opening moved out of the week (test-only data) | Rao is labelled "Next available · not this week / In 8 days". No alert, because others are still open this week. |
| Date range, all openings moved out of the week (test-only data) | "No openings this week" alert shown. All three are labelled "Next available · not this week". |
| Grid | n2: 416px + 416px; n1: 416px (1440px). Single column at ≤640px. |
| Alternative section | Present and collapsed by default; opens on activation (screenshot `d-03`). |
| Visual check | Screenshots below were reviewed. A stray "null" text node under the range line was found and fixed: empty optional nodes are now filtered before rendering. |

### Screenshots

`design/reviews/visual-corrections/`:
- Desktop: `d-01-summary`, `d-02-cards-two-matches`, `d-03-cards-alternative-expanded`, `d-04-table-wide`, `d-05-table-compact-evidence`, `d-06-review-footer`
- Mobile: `m-01-cards`, `m-02-time-slots`, `m-03-review-footer`

### Limitations

- The reference date is fictional and fixed. "This week" is the only relative timeframe parsed; other phrases fall back to showing all openings without a range line.
- The empty-range fallback was tested only with test-only data variants. The shipped mock data always has openings this week.
- The prototype data doesn't model insurance acceptance beyond network status. "Accepts your insurance" means "in network".
- The contrast of the new range and sort notes wasn't measured. They reuse existing tokens (`--color-text` and `--color-text-secondary-strong`).
- Headless Edge only. No screen-reader, real-device or cross-browser testing in this pass.
- **No WCAG conformance is claimed.**
