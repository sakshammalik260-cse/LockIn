# Original frontend pnpm files

These are the unchanged original nested workspace and lockfile, renamed with
`.original` extensions to preserve user files while removing the nested workspace
boundary. The active workspace and lockfile are at the repository root.

All original package resolutions were merged into the root lockfile without
upgrading or removing dependencies. The nested workspace's ignored build policy
for `sharp` and `unrs-resolver` now lives in the root `pnpm-workspace.yaml`.
Do not use these records for installs or dependency audits.
