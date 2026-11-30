# TCP Smart Rad for Home Assistant

<img src="assets/tcp-smart-rad.png" alt="TCP Smart Rad" width="128">

Unofficial custom integration for radiators controlled by the **TCP Smart Rad** app,
using its Firebase cloud backend. The API has been verified with a TCP SMAWRA1500WOIL1069 1,500 W radiator.
Other models using the same backend may work; Tuya-based TCP products and TCP+ are
not confirmed compatible.

## Install

### Custom repository

This integration is **not listed in the default Marketplace/HACS catalog**.
Install it by adding the GitHub repository yourself:

1. Open **Settings → Marketplace** on Home Assistant 2026.11 or later, or **HACS**
   on older installations.
2. Open the menu and select **Custom repositories**.
3. Enter `https://github.com/dparkinson/ha-tcp-smart-rad` as the repository URL
   and select **Integration** as the category/type.
4. Add the repository, find **TCP Smart Rad**, and download/install it.
5. Restart Home Assistant if prompted.
6. Open **Settings → Devices & services → Add integration → TCP Smart Rad**.
7. Enter the email and password used in the TCP Smart Rad app.

Restart Home Assistant after updating an already loaded integration.

### Manual installation

1. Copy `custom_components/tcp_smart_rad` into your Home Assistant configuration's
   `custom_components` directory, producing `/config/custom_components/tcp_smart_rad/manifest.json`.
2. Restart Home Assistant.
3. Open **Settings → Devices & services → Add integration → TCP Smart Rad**.
4. Enter the email and password used in the TCP Smart Rad app.

No YAML, Firebase developer account, API key entry or MQTT broker is required.
Internet access is required.

## Entities

Each discovered radiator becomes one Home Assistant device with:

- **Climate**: current probe temperature, target temperature, on/off, manual Heat
  mode and Auto (the existing radiator schedule). A target change selects manual
  mode and preserves the existing power state. Turn it on separately if required.
- **Temperature sensor**: probe reading, suitable for history and automations.
- **Last completed hour energy**: backend `kw_h`, in kWh.
- **Last completed hour effective power**: backend `effective_power`, in watts.
  This is an interval statistic, apparently runtime-derived; it is not instantaneous
  measured electrical power.
- **Last completed hour heating runtime**: backend `total_working_time`, in seconds.
- **Today reported energy**: today's aggregate if published by the backend.
- **Diagnostic binary sensors**: heating fault, probe fault, weak Wi-Fi, reported
  online, and raw open-window status.
- **Optional diagnostic sensors**, disabled by default: target temperature, rated
  wattage, raw warming status code, internal temperature value, last device sync.

History entities include their date or hour start as attributes. The last completed
hour searches the preceding five slots. Missing or denied history becomes unknown;
no consumption values are fabricated. Interval energy sensors are deliberately not
advertised as cumulative Energy Dashboard meters, and effective power is not given
measurement statistics because repeated hourly samples could be misleading.

Schedule editing, display settings, firmware updates, passwords, locks, tariff writes
and other unverified settings are not exposed as controls. Existing schedules are
preserved. Auto mode sends the documented `mode=auto` field, but its physical
behaviour still needs verification in Home Assistant. Only target, power, and mode
fields can be written by this client.

## Updates and availability

Device changes are received through an authenticated Firebase **Server-Sent Events
(SSE) stream**, one connection per account-linked radiator. Temperature, target,
mode, power, name and diagnostic changes from the app or other clients are reflected
as soon as Firebase sends them. A physical button change is visible after the
radiator uploads it; this integration cannot make that upload happen sooner.

Streams handle full snapshots, nested replacements, partial updates and deletions.
They reconnect with a fresh snapshot after disconnection, using exponential backoff
(up to 60 seconds plus jitter), and renew credentials before token expiry. Revoked
account credentials trigger Home Assistant reauthentication. Streams are cancelled
and HTTP responses closed when the integration unloads.

Device-state polling runs every 60 seconds **only for radiators without a healthy
stream**. It stops after a stream reconnects and supplies a valid snapshot. Quiet
streams remain healthy while Firebase keep-alives arrive; a 90-second socket read
timeout detects a stalled connection. Startup and newly discovered radiators also
receive an initial state read.

Account membership is checked every 15 minutes without re-reading existing healthy
radiators. Energy history has its own 15-minute schedule and refreshes at local
date changes; consumption statistics are not streamed. New radiators receive their
own streams. Commands always trigger an immediate read-back of the affected
radiator, even while streaming. Changes arriving during a fallback read take
precedence over its older snapshot.

The backend history timezone is unverified: queries assume the Home Assistant
configured timezone. Set that to the installation's timezone. Current data can be
stale even when a Firebase read succeeds. The diagnostic last-sync sensor helps
identify this. `is_alive` and window flags are backend claims, not independent
connectivity or window sensors. No `hvac_action` is guessed from temperatures or
`status_warming`; the latter's encoding is not verified.

## Credentials and privacy

Enter credentials through Home Assistant's setup UI. Home Assistant stores them
in its config-entry storage, under its normal configuration/backup security model;
this is **not an encrypted credential vault**. Secure your HA host and backups.
ID and refresh tokens are held in memory. Expired tokens are renewed; rejected
credentials start Home Assistant's reauthentication flow.

The client reads installations filtered by the authenticated user's ID, then only
linked radiators and their history. Errors omit request URLs, bodies, passwords,
and tokens. Diagnostic downloads use an allowlist and exclude account data,
serial numbers, radiator names, locations, passwords and schedule contents.

## Project and validation

- `custom_components/tcp_smart_rad/`: installable integration.
- `tests/`: mocked API, Home Assistant entity and config-flow tests.
- `tools/`: optional read-only live validation; never runs in Home Assistant.
- `dist/tcp_smart_rad-0.3.0.zip`: packaged custom_components directory after build.

Build the release ZIP with `.venv/bin/python tools/build_release.py`. The integration
ships its icon in `brand/`, supported by Home Assistant 2026.3 and later.

Run tests in an isolated environment:

```sh
uv venv --python 3.13
uv pip install --python .venv/bin/python -r requirements-dev.txt
.venv/bin/python -m pytest -q
.venv/bin/ruff check .
```

Tested with Home Assistant 2026.2.3 and Python 3.13, and deployed on Home Assistant
2026.11.3. A real cloud read is separate from lifecycle validation; automated tests
do not change physical radiator settings. See [CONTRIBUTING.md](CONTRIBUTING.md)
for test instructions and guidance on reporting bugs.

GitHub Actions runs HACS validation, hassfest, tests and lint on pushes and pull
requests. A separate release workflow publishes a GitHub release and integration
ZIP when a stable version tag such as `v0.3.0` is pushed, after version checks and
all validation jobs pass. Ordinary branch pushes do not publish releases, and no
workflow submits the repository to the catalog. See [the publishing checklist](.github/PUBLISHING.md)
for repository settings and release steps.

## Protocol references

- Public Firebase configuration: https://oem1-elife-cloud-prod.firebaseapp.com/__/firebase/init.json
- Equation/Rointe reference: https://github.com/AndreMiras/equation-connect.js
- Hourly energy-history reference: https://github.com/tggm/rointe-sdk

This is a community project, not an official TCP/Rointe integration. Cloud changes
can affect compatibility. The app's `temp_calc`, warming codes, monetary estimates
and open-window behaviour have not all been decoded.

## Version 0.2.0: real-time device updates

- Real-time device updates through Firebase streaming, including changes made in
  the TCP Smart Rad app or another client.
- Automatic reconnection with backoff and token renewal.
- Polling fallback when streaming is unavailable.
- Immediate cloud read-back after control commands.
- Existing account configuration and entity IDs are preserved when upgrading.

## Version 0.2.1

Uses the native temperature properties on newer Home Assistant releases while
retaining compatibility with the 2026.2 test environment. Diagnostics now report
stream event counts and whether the stream task is running, without device IDs.

## Version 0.3.0

State reads are now a fallback for disconnected streams rather than a continuous
60-second poll. Device discovery and energy history run independently every 15
minutes. Command verification reads only the radiator being controlled. Diagnostics
include stream connection health as well as event counts.

## Support

If this integration has been useful to you, you can support its development by
buying me a coffee. Thank you!

<a href="https://buymeacoffee.com/dparkinson"><img src="https://cdn.buymeacoffee.com/buttons/v2/default-yellow.png" alt="Buy me a coffee" height="60" width="217"></a>
