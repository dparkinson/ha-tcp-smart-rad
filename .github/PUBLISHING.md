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

1. Keep `manifest.json` and `pyproject.toml` on the same stable version.
   Write user-facing notes in `release_notes/<version>.md`; these become the
   GitHub release body, followed by GitHub's generated changelog.
2. Commit the version changes and push the branch, including the release workflow.
3. Create and push the matching tag:

   ```sh
   git tag v0.3.0
   git push origin v0.3.0
   ```

4. The **Release** workflow checks that the tag matches both version files, then
   runs the reusable validation workflow: HACS, hassfest, tests and lint.
5. Only after every check succeeds, it builds the integration ZIP and publishes a
   full GitHub release with the ZIP attached and automatically generated notes.
6. Check installation as a custom integration repository in Marketplace/HACS.

Ordinary branch pushes do not publish releases. Tags must use `vMAJOR.MINOR.PATCH`;
prerelease tags are not supported by this workflow. An invalid or mismatched tag
fails before validation/publishing. No personal access token is required: only the
publishing job receives `contents: write` on GitHub's built-in workflow token.

For a local preflight, run `.venv/bin/python tools/check_release.py v0.3.0`.
Build a ZIP locally with `.venv/bin/python tools/build_release.py` if needed.

Use the source-tree layout in this repository for Marketplace/HACS installs.
The ZIP is a convenience download for manual installation; `zip_release` is not
enabled in `hacs.json`.

## Catalog submission — not requested yet

Only after an explicit decision to submit: fork `hacs/default`, add
`dparkinson/ha-tcp-smart-rad` alphabetically to its `integration` list on a new
branch, and open the catalog PR with links to passing checks and the release.
No workflow here creates that PR.
