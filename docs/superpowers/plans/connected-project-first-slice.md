# Project setup and journeys implementation plan

**Goal:** Provide a usable demo project workflow and accurately communicate connected staging availability.

**Architecture:** Extend the existing authenticated project interface and expose the saved approval state in project reports. Keep execution constrained to bundled fixtures.

**Tech Stack:** FastAPI, SQLite, vanilla HTML and JavaScript, Playwright.

**Spec:** docs/superpowers/specs/connected-project-first-slice.md

- [ ] Test approval state before and after sharing, including project authorization.
- [ ] Show demo selection, disabled staging, actionable step controls and persistent sharing state.
- [ ] Exercise both fixture journeys on mobile and desktop, and verify direct result and evidence authorization.

## Visual revision
Ink #191522, violet #6024ea, lilac #f4efff, line #e1dfe8, paper #ffffff.
Use compact system sans controls and tight bold display titles. Left align the title with the journey. Follow the folded wing mark with a dotted path linking browser action icons.
Desktop [journey | run] / [steps | selected action]
Phone [journey] / [steps] / [run] with a sheet on selection.
Review against the approved concept ruled out the long settings form. Keep project administration off the editing canvas.
