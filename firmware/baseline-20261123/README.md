---
title: "Firmware baseline 2026-11-23"
type: reference
status: frozen
tags: [pathguide, firmware, baseline]
created: 2026-11-23
updated: 2026-11-23
related:
  - "[[STATUS]]"
  - "[[REFACTOR]]"
  - "[[TESTING]]"
---

# Firmware baseline (as received, 2026-11-23)

Frozen copy of the team's firmware **before any change** (`Sketch.ino`, renamed to `pathguide.ino`, and `Camera.h`).
It's the rollback target in [[TESTING]] §5 and the "before" side of the [[REFACTOR]] fixes.

- **Don't edit these files.** Work in `firmware/pathguide/`.
- To roll back: copy both files over `firmware/pathguide/`, then flash.
- Not a buildable sketch folder (the folder name doesn't match `pathguide.ino`), on purpose.
- Delete this folder once the baseline is a git tag (`baseline-20261123`, see [[STATUS]]).
