# Publishing checklist

Preparing this repository does not submit it to the HACS/Marketplace catalog.
Catalog submission is a separate maintainer action.

## GitHub repository settings

Before publishing a release, check the settings for `dparkinson/ha-tcp-smart-rad`:

- Visibility: public.
- Description: `Home Assistant integration for TCP Smart Rad radiators, with real-time updates and energy history.`
- Issues: enabled.
- Topics: `home-assistant`, `custom-integration`, `hacs`, `tcp-smart`, `radiator`, `firebase`.

These are GitHub settings; files in this repository do not apply them automatically.

## Validate

1. Push the prepared branch when ready.
2. Wait for all jobs in the **Validate** workflow to pass: HACS validation,
   hassfest, and tests/lint. Do not skip or ignore validation checks.
3. Resolve any checks depending on GitHub settings before making a release.

The workflow also runs on pull requests, daily, and on demand. It uses only a
read-only GitHub token and does not post pull-request comments or publish anything.

## Release

1. Keep `manifest.json` and `pyproject.toml` on the same version.
2. Build the archive with `.venv/bin/python tools/build_release.py`.
3. After the checks pass, publish a full GitHub release for that version, such as
   `v0.3.0`, with release notes and the built ZIP. A tag alone is not sufficient
   for a catalog submission.
4. Check installation as a custom integration repository in Marketplace/HACS.

Use the source-tree layout in this repository for Marketplace/HACS installs.
The ZIP is a convenience download for manual installation; `zip_release` is not
enabled in `hacs.json`.

## Catalog submission — not requested yet

Only after an explicit decision to submit: fork `hacs/default`, add
`dparkinson/ha-tcp-smart-rad` alphabetically to its `integration` list on a new
branch, and open the catalog PR with links to passing checks and the release.
No workflow here creates that PR.
