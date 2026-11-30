# Contributing

Bug reports and pull requests are welcome. Include your Home Assistant version,
radiator model, and a description of what you expected to happen.

Never attach account passwords, Firebase tokens, raw login responses, or a full
database export. Home Assistant's integration diagnostics use an allowlist, but
review any attachment before posting it publicly.

## Development

Use Python 3.13 and an isolated environment:

```sh
uv venv --python 3.13
uv pip install --python .venv/bin/python -r requirements-dev.txt
.venv/bin/python -m pytest -q
.venv/bin/ruff check .
.venv/bin/ruff format --check .
```

Tests use mocked accounts and transport responses. The setup/unload test runs
real Home Assistant platform code. Do not add real credentials or personal
device data to fixtures.

For a read-only check against your own account:

```sh
.venv/bin/python tools/live_probe.py --stream-seconds 15
```

This prompts locally for your login and does not save it. It reads device and
history data and opens a short stream. It never changes radiator settings.

Keep control writes limited to fields with verified behaviour. Label estimates
and interval statistics clearly; do not present rated power as live consumption.
Add a regression test when changing authentication, streaming or control logic.
