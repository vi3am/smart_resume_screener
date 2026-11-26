# Rive Empty State Assets

Drop compiled `.riv` animations into this directory to activate interactive Rive empty states automatically — no code changes required.

## Supported Filenames

| Preset | Filename | Target Screen(s) |
| :--- | :--- | :--- |
| `empty-jobs` | `empty-jobs.riv` | Dashboard & Jobs empty state |
| `empty-search` | `empty-search.riv` | Filtered job search empty state |
| `empty-resumes` | `empty-resumes.riv` | Job resumes table empty state |
| `empty-batches` | `empty-batches.riv` | Upload batch history empty state |
| `empty-screening` | `empty-screening.riv` | Screening & ranking empty state |

## Recommended State Machine Contract

- **State machine name:** `State Machine 1`
- **Optional inputs:**
  - `hover` (Boolean) — set `true` on pointer enter, `false` on pointer leave
  - `click` (Trigger) — fired on click

## Recommended Monochrome Palette

- Ink Primary: `#111111`
- Charcoal Accent: `#4a4a47`
- Muted Slate: `#8a8a85`
- Border / Track: `#e6e6e1`
- Warm Canvas: `#f7f7f5`
