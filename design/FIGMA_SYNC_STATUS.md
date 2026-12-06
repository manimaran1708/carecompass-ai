# Figma synchronization: progress checkpoint

- **File:** https://www.figma.com/design/wx53NKxHRn82ZEF5qCjwqI (existing personal file; no new file created)
- **Account:** verified with whoami (personal Gmail, Mani Maran's team, `team::1302565764981836388`)
- **Source of truth:** frontend at commit `c055771`
- **Scope:** reduced because of the usage limit. Design-system components and desktop results come first. Mobile screens, product strategy and prototype connections are deferred.

## Pages

| Page | ID | State |
|---|---|---|
| 01 — Product Strategy | `0:1` | Concise strategy board `47:6772` (problem, objectives, needs as hypotheses, journey, IA, simulated vs planned agentic flow, principles) |
| 02 — Design System | `1:2` | In progress (components below) |
| 03 — UI & Prototype | `1:3` | Renamed in place from "03 — Experience Screens". Homepage frames updated in place (IDs kept) and renamed D01/M01. |

## Foundations (done)

- Existing collections were extended, not duplicated: Primitives, Color, Spacing and Radius. There are now 104 variables.
- **22 variables added:**
  - Colour: text disabled, on-brand-soft and link-hover; primary-tint; action disabled.
  - Colour: status info fg/bg; coverage in-network and out-network (+bg); citation evidence-rule; agent working/done/waiting/error; skeleton-sheen; overlay scrim (rgba 15,23,42,.48).
  - Size: icon-sm, icon-md and icon-lg (16, 20 and 24); focus-ring (3).
- All new variables have scopes set and WEB code syntax (`var(--…)`).
- **10 text styles added:**
  - App/Title, App/Body Strong, App/Body Medium, App/Supporting Strong, App/Supporting Medium.
  - App/Overline, App/Key Figure, App/Button, App/Button Small.
  - Editorial/Section Title (Source Serif 4 SemiBold 32).
- Effect styles Elevation/xs–lg already existed and are reused.

## Components on page 02 (done)

| Component | Node ID | Variants and properties |
|---|---|---|
| Icons / UI (sprite) frame | `22:81` | 26 icon components built from the product SVG sprite (stroke 1.8 outline, 2.2 small glyphs) |
| Existing icons, Brand/Mark | `2:17` frame | Kept |
| Button | `23:146` | Variant (Primary, Secondary, Ghost) × State (Default, Hover, Pressed, Focus, Disabled), plus Size=Small. Properties: Label, Show icon, Icon swap |
| Icon Button | `23:187` | Style (Ghost, Outline) × State (5), Icon swap |
| Checkbox | `23:212` | Checked × State (Default, Focus, Disabled), Label |
| Select | `23:229` | State (4), Value |
| Segmented/Item | `23:258` | Selected × State |
| Segmented Control | `23:301` | Value (Cards, Table) |
| Chip / Suggested Follow-up | `23:308` | State (3), Label |
| Citation Marker | `23:315` | Default, Active, Focus; Number |
| Badge | `23:368` | Tone (In network, Out of network, Info, Neutral, Error, Soonest, Closest, Simulated) × Size |
| Button/Sign in | `26:165` | On photo (original `2:69`, ID preserved), On light, Icon only |
| Nav Link | `3:206` | Existing set extended with Theme (On photo, On light); IDs preserved |
| Brand | `26:205` | On photo, On light, App, Footer |
| Tag/Unavailable | `26:206` | — |
| Nav Menu | `26:236` | Find care, Benefits |
| Nav Note | `26:249` | Sign in, Help |
| Header/Home | `26:348` | Desktop and Mobile × Transparent and Floating |
| Header/App | `26:411` | Desktop, Mobile (compact header, intentional exception) |
| Mobile Nav Panel | `26:412` | — |
| Provider Avatar | `29:299` | Tone × Size |
| Icon Tile | `29:327` | 6 tones |
| Suggested Question Card | `29:364` | State (3); Category, Question |
| Benefit Summary Card | `29:419` | Covered, Per visit, Action needed |
| Availability Indicator | `29:448` | This week, Not this week, Unavailable |
| Cost & Referral Tile | `29:480` | In-network cost, Out-of-network cost, Referral required, No referral |
| Results Info Line | `29:497` | Range, Sort rule, Tool source |
| Provider Card | `33:998` | Type (Soonest, Closest, Out of network) × Device (Desktop 416, Mobile 358). States for Soonest: Default, Time selected, Request sent |
| Table/Header | `33:1037` | Wide, Compact |
| Table/Group Row | `33:1046` | In network or Alternative × Wide or Compact |
| Table/Row | `33:1198` | Network × Layout; Show selection (boolean) |
| Out-of-Network Section | `33:1365` | Expanded × Device |

| Calendar Date Tile | `34:940` | Default, Hover, Selected, Focus, Full |
| Time Slot | `34:969` | State (Default, Hover, Selected, Focus) × Earliest; Time |
| Selected-time Summary | `34:986` | Empty, Selected (cost and referral line) |
| Review Detail Row | `34:1013` | Default, In network, Out of network, Cost |
| Cost Disclosure | `34:1039` | Expanded false/true ("How we estimated this") |
| Request Success Header | `34:1040` | — |

| **Session 2:** App/Answer text style | — | 17/160 |
| User Message | `36:936` | Query |
| Response Header | `36:938` | — |
| Activity Status | `36:1046` | Complete (collapsed/expanded), In progress, Failed |
| AI Answer | `36:1047` | Answer text + citation markers |
| Alert | `36:1091` | Info, Warning, Error (Try again), Success |
| Evidence Card | `36:1119` | Document (Default/Highlighted), Tool |
| Evidence Panel | `36:1120` | 3 plan documents + 2 tool results |
| Loading Skeleton | `36:1190` | — |
| Empty State | `36:1198` | — |
| Composer / Follow-up | `36:1223` | Desktop, Mobile |
| App Sidebar | `36:1224` | — |
| Appointment Drawer | `37:1991` | Step (Choose time, Time selected, Review, Submitted) × Device (Desktop drawer 518, Mobile bottom sheet 390) |

Page 02 sections: Actions & Inputs `23:73`, Navigation `26:155`, Healthcare Components (see the section on the page). Every component uses auto layout, variable-bound colours, spacing and radii, text styles, nested instances and descriptions.

## Screens on page 03 (session 2)

| Frame | Node ID |
|---|---|
| D03 — Search results: provider cards | `41:1671` |
| D04 — Search results: comparison table | `41:2048` |
| D05 — Evidence panel expanded (compact table) | `41:2427` |
| D06 — Provider comparison (2 selected) | `41:2851` |
| D07 — Appointment drawer | `41:3246` |
| D08 — Appointment drawer: selected time | `41:3422` |
| D09 — Request review | `41:3602` |
| D10 — Simulated request submitted | `41:3764` |

| D11 — Search error and retry | `47:6560` |
| D01 — Full homepage (was Home desktop) | `4:2` |
| M01 — Full homepage (was Home mobile) | `4:119` |
| M02 — Mobile navigation open | `44:6057` |
| M03 — Search results (mobile) | `44:5318` |
| M07 — Bottom sheet: choose time | `44:5531` |
| M08 — Bottom sheet: time selected | `44:5676` |
| M09 — Request review (mobile) | `44:5825` |
| M10 — Simulated request submitted (mobile) | `44:5956` |

## Prototype (session 3)

- Flow starting points: **Desktop — Primary journey** (`4:2`), **Mobile — Primary journey** (`4:119`), **Desktop — Error and retry** (`47:6560`).
- About 90 native On Click Navigate reactions are set: Dissolve between screens, Smart Animate between drawer steps and the Cards/Table/Evidence views. Scrim clicks close the drawer or sheet.
- Interactive component variants (Change To) on page 02:
  - Out-of-Network Section, Cost Disclosure and Activity Status toggle open and closed.
  - Activity Failed → In progress → (after 1.6 s) Complete.
  - Alert Error "Try again" → Success.
  - Hover states on Button, Icon Button, Time Slot, Date Tile, Chip and Suggested Question Card.
- Structural check: every frame has an outgoing link, and D01 reaches D03–D10 and M01 reaches M02–M10.
- Not yet verified in Present mode, which the API cannot drive.

## Pending

- Verify in Present mode, set the device presets (Desktop and iPhone 14/15), and set sharing.
- Not built: mobile comparison table (M04–M06), floating-header D02, and portfolio Section labels and handoff annotations on page 03.

## Previously pending (now done)


**Priority, if usage permits**
1. Appointment: the core components are done. Still to do: the assembled Drawer (desktop) and Bottom Sheet (mobile) compositions.
2. AI components: user message, answer, activity, evidence card and panel, alert or uncertainty, loading, empty, error, retry.
3. Desktop results screens D03–D05 and D07–D10 on page 03, assembled from instances.
4. Update the existing desktop homepage `4:2`:
   - "Book a visit" becomes "Request a visit" (description "Choose a time that works for you").
   - Replace the one-line footer with the Try asking, How it works, Trust and full footer sections.

**Deferred until usage resets**
- Mobile screens M01–M10.
- Product strategy page.
- AI experience states section.
- Prototype connections.
- Handoff annotations.
- Portfolio section labels on page 03.
- Final screenshots.

## Known notes

- Per-variant text is unbound on purpose in Badge, Benefit Summary Card and Provider Avatar, because a shared TEXT property would force identical text on every variant. Override the text directly on instances.
- Homepage section reference screenshot (local, not in the repo): a full-page capture of index.html at 1440px.
