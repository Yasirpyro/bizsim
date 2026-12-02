# BizSim design tokens

Use the green dashboard in `ref-designs` for navigation, cards, charts, and activity. Use the architectural references for framing the cutaway and pairing imagery with compact data panels. Use the screen with mixed light and dark panels for the two surface palettes.

## Color

| Token | Light | Dark |
| --- | --- | --- |
| Canvas | `#F2F5F1` | `#101A16` |
| Surface | `#FFFFFF` | `#192721` |
| Raised surface | `#E8EFEA` | `#24342C` |
| Text | `#182820` | `#EDF4EE` |
| Muted text | `#52655A` | `#A9BCB0` |
| Border | `#C5D0C8` | `#3F5548` |
| Primary action | `#17634C` | `#82D9B1` |
| Text on primary | `#FFFFFF` | `#10271D` |
| Focus | `#17634C` | `#A1F2CF` |
| Comparison | `#654AA6` | `#C3AEFF` |
| Warning text | `#875100` | `#FFC981` |
| Error text | `#A92D3E` | `#FF9AA6` |

## Type and spacing

- Use Manrope for Latin body text, controls, figures, and the wordmark. Use Instrument Serif Italic for the hero emphasis. Use Noto Sans Arabic when Urdu is supported. Enable tabular figures for PKR values.
- Use a slate and amber palette on onboarding. Keep the architectural photograph on the right and reserve the left for the headline and controls.
- Use the BizSim monogram beside the wordmark in the navigation. The tab icon uses the monogram alone.
- Use 32 px for the page title, 20 px for section titles, 14–16 px for body text, and 12 px for secondary labels. Use 1.5 line height for Latin text and allow more space for Urdu.
- Use a 4 px spacing unit. Use 8 px inside compact controls, 16 px in cards, and 24 px between sections. Use 16 px side padding at 390 px and 24 px at 1440 px.
- Use 8 px control radius, 16 px card radius, and 24 px scene radius. Use a 1 px border and a soft 12 px shadow for raised panels.

## Workspace

- Use a compact navigation rail and a top bar for day, cash, and score. Put the cutaway in the main area and the Ledger and Agent Log tabs to its right. Put the timeline below the scene, followed by active decisions.
- At narrow widths, put the scene, timeline, decision controls, and data tabs in one column. Keep the primary action visible and use logical CSS properties for RTL.
- Use a 2 px chart stroke. Use a solid line for the original and a dashed line for the branch. Label both series and put the same values in a table. Align numeric table values at the end.
- Use a consistent line icon set with visible labels or accessible names. Mark warnings, changes, and decisions with text and shape as well as color.
- Show a static placeholder for each loading region and give it a status label. Show the reason and available action for empty, error, and fallback states.
- Use 150–200 ms transitions for controls. Remove decorative movement and the auto tour when reduced motion is enabled. Verify the implemented screens at 1440 px and 390 px.
