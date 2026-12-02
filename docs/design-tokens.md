# BizSim design tokens

Use the architectural onboarding screen as the reference for the rest of BizSim. Use slate surfaces, warm white text, and amber actions. Keep the cutaway on a blue-black ground with warm timber and cool steel.

## Color

| Token | Value |
| --- | --- |
| Canvas | `#111B24` |
| Surface | `#192733` |
| Raised surface | `#223340` |
| Text | `#F5F3EE` |
| Muted text | `#B2C2D0` |
| Panel border | `#394B5D` |
| Control border | `#6C8092` |
| Primary action and focus | `#F0C394` |
| Text on primary | `#21190F` |
| Cash inflow | `#B0CEFA` |
| Comparison | `#E0CBFA` |
| Error and cash outflow | `#FFADB0` |

## Type and spacing

- Use Manrope for Latin body text, controls, figures, and the wordmark. Use Instrument Serif Italic for hero emphasis and workspace titles. Use Noto Sans Arabic when Urdu is supported. Enable tabular figures for PKR values.
- Keep the architectural photograph on the right of onboarding. Reserve the left for the headline and controls.
- Use the BizSim monogram beside the wordmark in the navigation. The tab icon uses the monogram alone.
- Use 54 px for the workspace title on desktop and 40 px on small screens. Use 14–16 px for body text and 12 px for secondary labels. Use 1.5 line height for Latin text and allow more space for Urdu.
- Use a 4 px spacing unit. Use 8 px inside compact controls, 16 px in cards, and 24 px between sections. Use 16 px side padding at 390 px and 24 px at 1440 px.
- Use 8 px control radius, 16 px card radius, and 24 px scene radius. Use a 1 px border and a soft 12 px shadow for raised panels.

## Workspace

- Use a compact navigation rail and a top bar for day, cash, and score. Put the cutaway in the main area and the Ledger and Agent Log tabs to its right. Put the timeline below the scene, followed by active decisions.
- Group the balances in one strip with dividers. Use amber for the main action and progress, blue for inflows, and rose for outflows. Include arrows and signed amounts in the ledger.
- At narrow widths, put the scene, timeline, decision controls, and data tabs in one column. Keep the primary action visible and use logical CSS properties for RTL.
- Use a 2 px chart stroke. Use a solid line for the original and a dashed line for the branch. Label both series and put the same values in a table. Align numeric table values at the end.
- Use a solid blue bar for original replay results and a dashed lilac bar for the branch. Keep the report slate for screens and use dark text on a light page for print.
- Use a consistent line icon set with visible labels or accessible names. Mark warnings, changes, and decisions with text and shape as well as color.
- Show a static placeholder for each loading region and give it a status label. Show the reason and available action for empty, error, and fallback states.
- Use 150–200 ms transitions for controls. Remove decorative movement and the auto tour when reduced motion is enabled. Verify the implemented screens at 1440 px and 390 px.
