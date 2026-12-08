# Compliance report — Photocatalyst talk — unadapted (planted violations) vs template Institute Seminar Template 2026

| rule | verdict | evidence | action |
|---|---|---|---|
| R-01 Slide size matches template | **fail** | template 13.333x7.5in vs deck 10.0x7.5in | Resize deck to template geometry before mapping. |
| R-02 Every slide uses a template layout; content sits in placeholders (free elements logged) | **fail** | s03: layout 'Old Template Layout' not in template inventory | Re-map flagged slides onto template layouts. |
| R-03 Text uses theme fonts (real inheritance) | **fail** | s01/title: font 'Comic Sans MS' not a theme font | Replace direct font names with theme slots. |
| R-04 Text/emphasis colors come from the theme palette | **fail** | s01/title: color #FF0000 not in theme palette | Map ad-hoc colors to theme palette entries. |
| R-05 No text below the readable floor (14.0pt body) | **fail** | s02/body: 10pt below floor 14.0pt | Re-flow, split, or re-layout flagged slides; do not shrink. |
| R-06 No placeholder overflow (estimated lines within capacity) | **fail** | s02/body: needs ~16 lines, capacity 12 | Tighten, move detail to notes/appendix, split, or re-layout. |
| R-07 Figures scaled proportionally (aspect deviation <= 1%) | **fail** | s02/Fig. 1: aspect 1.5 -> 1.9 (26.7% deviation) | Re-place figures with locked aspect ratio. |
| R-08 Every figure/table has a caption | **fail** | s02/Fig. 1: no caption | Add captions in the template caption position. |
| R-09 Required slides present (title, conclusions) | **fail** | missing: conclusions | Add the missing required slides. |
| R-10 Footer/slide-number policy applied deck-wide | **fail** | missing numbers on: s02, s03 | Enable master footer/numbers on flagged slides. |
| R-11 Figure/table numbering consistent (references resolve, numbered items referenced) | **fail** | unresolved refs: none; unreferenced items: ['Fig. 1'] | Renumber consistently and fix in-text references. |
| R-12 Body text contrast >= 4.5:1 | **pass** | text on background = 17.40:1 |  |
| R-13 Slide count within task limit (10) | **pass** | 3 slides |  |

## Layout mapping

| slide | role | layout | in template |
|---|---|---|---|
| s01 | title | Title Slide | yes |
| s02 | content | Title and Content | yes |
| s03 | content | Old Template Layout | NO |

## Per-slide flags

- `s01` **non_theme_font**: title: 'Comic Sans MS'
- `s01` **non_theme_color**: title: #FF0000
- `s02` **shrink_to_fit**: body at 10pt (floor 14.0pt)
- `s02` **overflow_risk**: body: ~16 lines > capacity 12
- `s02` **figure_distortion**: Fig. 1: aspect deviation 26.7%
- `s02` **missing_caption**: Fig. 1 has no caption
- `s03` **unknown_layout**: layout 'Old Template Layout' not in template
