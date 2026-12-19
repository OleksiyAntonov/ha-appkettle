<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# User guide

> [!WARNING]
> Commands are only sent on explicit user action. Only switch the kettle on
> when it contains water, and stay close by while it is heating.

## Supported devices

| Device | Firmware | Status |
| --- | --- | --- |
| AppKettle Wi-Fi kettle (1.7 l) | 0.4.9 | Tested on one unit; other firmware versions are unverified. |

The kettle must already be connected to your Wi-Fi network. Wi-Fi pairing is
out of scope; use the independent
[AppKettle Revival pairing guide](https://github.com/narthexfire/appkettle-revival/blob/main/docs/re-pairing.md)
to connect it first. This guide has not been verified by this project.

## Installation

Requirements:

- Home Assistant 2026.3.0 or newer.
- The kettle has already joined your Wi-Fi network. This integration cannot
  pair it; follow the [AppKettle Revival pairing guide](https://github.com/narthexfire/appkettle-revival/blob/main/docs/re-pairing.md)
  first if needed. Close any other controlling app so Home Assistant can connect.

### Marketplace (Home Assistant 2026.11 and newer)

Until AppKettle is listed in the default catalog:

1. Go to **Settings → Marketplace**, open the menu and add
   `https://github.com/OleksiyAntonov/ha-appkettle` as a custom repository
   of type **Integration**.
2. Install **AppKettle** and restart Home Assistant.

### HACS (Home Assistant before 2026.11)

1. In HACS, add `https://github.com/OleksiyAntonov/ha-appkettle` as a custom
   repository of category **Integration**.
2. Install **AppKettle** and restart Home Assistant.

### Manual

Copy `custom_components/appkettle` into your Home Assistant
`config/custom_components/` folder and restart Home Assistant.

AppKettle ships its own light and dark integration icons in
`custom_components/appkettle/brand/`.
Keep this folder when copying the integration manually. Home Assistant loads
the icons locally; no separate logo download is needed.

With every installation method, Home Assistant installs the required
`aioappkettle` library version from PyPI when the integration first loads,
so it needs internet access once at that point.

### Use case: set up in one segment, operate in another

The kettle address can be a DNS host name instead of an IP address. Home
Assistant stores the name and resolves it on every connection, so the kettle
can change networks without reconfiguring the integration:

1. Put the kettle temporarily into the same network segment (VLAN) as Home
   Assistant, so the setup can list it with its IMEI.
2. Create a DNS record, for example `kettle.iot.example`, pointing to its
   current address, and enter this name as **Host** during setup.
3. Move the kettle to its isolated segment and update the DNS record to the
   new address.
4. Restart Home Assistant or reload the AppKettle entry. The integration
   reconnects to the new address; IMEI, calibration and entities stay.

Your DNS server and the Home Assistant host may cache the old address until
the record's TTL expires; keep the TTL short while moving the kettle. The
kettle list (discovery) only works in the kettle's own segment (see below);
the IMEI check, status and commands use TCP and work across routed segments.
If the name points to another device, the integration stays disconnected and
logs an error instead of controlling it. See [Network requirements](#network-requirements)
for the ports, directions and the functions that are blocked in a routed
segment.

## Configuration

Go to **Settings → Devices & services → Add integration → AppKettle**.

First confirm both statements; setup cannot continue until both are ticked,
and the kettle is not contacted before that:

- **The kettle is in an isolated network** — it is connected to a separate
  network without internet access that only the Home Assistant server can
  reach. The kettle has no authentication or encryption.
- **I accept the risks of use** — you use the integration and the kettle at
  your own risk; see sections 7 and 8 of the
  [Apache License 2.0](https://www.apache.org/licenses/LICENSE-2.0) for the
  warranty disclaimer.

Ticking the boxes does not check or secure your network; isolating the
kettle is up to you.

Home Assistant then sends one read-only discovery probe and listens for five
seconds. Kettles that answer and are not configured yet are listed as
`IMEI (IP address)`. Select one to prefill the next step, or leave the
selection empty to type the values yourself. Kettles only answer within the
same network segment as Home Assistant; if none answer, the list is skipped.

Then enter or check:

| Field | Description |
| --- | --- |
| Host | IPv4 address or DNS host name of the kettle, for example `192.0.2.10` or `kettle.iot.example`. Give it a fixed DHCP lease. |
| IMEI | Device identifier reported by the kettle. It cannot be changed after setup. |

Setup connects over TCP, sends only `KeepConnect` and checks that the device
reports the entered IMEI, also from another network segment. A different IMEI
or a device that reports none is refused. IPv6 addresses and URLs are not
accepted.

The host can be changed at any time with **Reconfigure**, which does not ask
for the confirmations again and works even while the kettle is offline. If the
new address cannot be reached, the form stays open with an error; tick **Save
even if unreachable** to keep it anyway, for example while the kettle is
moving to another segment. Its IMEI is then checked when the kettle connects:
the integration never controls a device with another IMEI. The IMEI is never
offered there; to use another kettle, add a new entry.

### Network requirements

The kettle uses two ports. Home Assistant always initiates the traffic; the
kettle never needs to open a connection to Home Assistant or the internet.

| Port | Protocol | Direction | Used for | Across routed segments |
| --- | --- | --- | --- | --- |
| 6002 | TCP | Home Assistant → kettle, return traffic allowed (stateful) | IMEI check, status, commands, device information (API 33), name write | Yes, with a firewall rule |
| 15103 | UDP | Home Assistant → kettle probe; the kettle replies with a **broadcast** to port 15103 in its own subnet | Kettle list during setup, kettle name, name read-back, water-level calibration, discovery firmware version, missing water-level fallback | No; needs the same segment or a UDP broadcast relay |

Allow nothing from the kettle to Home Assistant's segment and no internet
access for the kettle. A unicast UDP 15103 firewall rule alone does not help:
the reply is a broadcast that a router does not forward.

**Network segment** (diagnostic sensor) shows where the kettle is relative to
Home Assistant. After each connection the integration compares the address of
the TCP session (for a DNS host, the address it resolved to) with the IPv4
subnets of all Home Assistant network adapters:

| Network segment | Meaning | Behaviour |
| --- | --- | --- |
| Same as Home Assistant (`local`) | The kettle is in a subnet of a Home Assistant adapter | All functions available |
| Routed (`routed`) | The kettle is in another subnet | No discovery probe is sent. **Kettle name** shows the last verified name with attribute `cached: true` and cannot be edited; **Recalibrate** is refused, **Reset calibration** stays available; the discovery firmware version is not refreshed. Status, commands, Connected, IP address and the stored calibration keep working |
| Unknown | No connection yet, or no adapter address known | Nothing is blocked |

The check uses subnets, not reachability: with a UDP broadcast relay the
segment still shows **Routed** and the discovery functions stay blocked. In
that case, perform naming and calibration while the kettle is in Home
Assistant's segment. The last verified name is stored in the config entry and
survives restarts; entries created before this check use the device name.

To move the kettle into another segment, for example from Home Assistant's
`192.0.2.0/24` to an IoT segment `198.51.100.0/24`:

1. While both are in the same segment, check that **Network segment** is
   **Same as Home Assistant**, the kettle name is shown and the water-level
   calibration is done.
2. On the router or firewall, allow TCP from the Home Assistant host to the
   kettle's new address, port 6002, with return traffic. Do not add rules from
   the kettle's segment to Home Assistant or the internet.
3. Give the kettle a fixed DHCP lease in the new segment and move it, for
   example by changing its Wi-Fi network or the VLAN of its access point.
4. Update the DNS record or use **Reconfigure** with the new address (tick
   **Save even if unreachable** if it cannot be reached yet).
5. Check that **Connected** is on, **Network segment** shows **Routed** and
   **Kettle name** shows the stored name.

## Entities

| Entity | Type | Notes |
| --- | --- | --- |
| Connected | Binary sensor (connectivity) | Diagnostic, enabled; live connection to the powered base |
| On base | Binary sensor | Enabled; on while the kettle is seated, off while lifted, unknown until the position is known; see [Restarting Home Assistant](#restarting-home-assistant) |
| Temperature | Sensor (°C) | Current water temperature; unknown off the base, when the attributes `last_temperature_c` and `last_reading` show the last measurement of the current connection and when it was received |
| Target temperature | Sensor (°C) | Last requested temperature |
| Estimated heating time remaining | Sensor (min) | Approximate water-only heating time, available only during heating with valid calibrated volume, temperature, reported target and nominal power |
| Water volume | Sensor (mL) | Fill level; needs a calibration (see below) |
| State | Sensor (enum) | off_base, needs_reseat, standby, ready, heating, keep_warm, unknown; attribute `state_code` holds the raw code |
| Keep-warm time remaining | Sensor (min) | Diagnostic, disabled by default; zero in ready when known, with the original value in `reported_minutes` |
| Raw water level | Sensor | Diagnostic, disabled by default; uncalibrated |
| IP address | Sensor | Diagnostic; for a DNS host the address it resolved to, unknown before the first connection |
| Network segment | Sensor (enum) | Diagnostic, enabled; `local` or `routed` relative to Home Assistant's subnets, unknown before the first connection (see [Network requirements](#network-requirements)) |
| Wi-Fi network | Sensor | Diagnostic, disabled by default |
| MCU firmware version | Sensor | Diagnostic, disabled by default; distinct from the discovery firmware version |
| Rated power | Sensor (W) | Diagnostic, disabled by default; nominal rating, not live power consumption |
| Heating estimate power | Number (W) | Local configuration, 0–10000; zero uses the reported rating, a positive value overrides it |
| Response time | Sensor (ms) | Diagnostic, disabled by default; TCP connection time |
| Kettle name | Text | Configuration, enabled; literal device name, 1–32 UTF-8 bytes; attribute `cached` is true when the stored name is shown in a routed segment |
| Boil | Button | Heats to the boil settings below; refused off the base |
| Stop | Button | Stops heating and keeping warm |
| Start keeping warm | Button | Uses the keep-warm duration below (1–30 min); observed on the owner's kettle |
| Standby | Button | |
| Reconnect | Button | Diagnostic; only while disconnected, connects at once instead of waiting for the automatic retry |
| Boil target temperature | Number (°C) | Configuration, 40–100, default 100 |
| Keep warm duration | Number (min) | Configuration, 0–30, default 0 (off); used by Boil and Start keeping warm |
| Max safe water level for boil enabled | Switch | Configuration, enabled, default on; see [Boil water limit](#boil-water-limit) |
| Boil water limit | Sensor | Diagnostic, enabled; measured raw level, unknown until measured, attribute `volume_ml` when calibrated; see [Boil water limit](#boil-water-limit) |
| Water above boil limit | Binary sensor (problem) | Enabled; on while the settled volume exceeds the limit, unknown until it settles; attributes `limit_ml`, `stable_volume_ml`, `limit_enabled`, `after_placement` |

Command buttons are unavailable while **Connected** is off. The device page
shows the IMEI as serial number, next to the firmware version.
The estimated heating time uses the energy required for the calibrated water
volume and reported temperature difference divided by nominal heater power.
Each kettle status update refreshes the rounded-up minute state and the
`estimated_seconds` attribute (whole seconds, rounded up). The estimate excludes
heat loss and the kettle's thermal mass; it is not a device-reported countdown.
When the rating is not reported, enter
the rating from this kettle's label in **Heating estimate power**. Zero selects
the reported rating, not a zero-watt heater. Missing inputs remain unknown.
Above 1700 ml the estimate uses the extrapolated volume; readings above
2500 ml are treated as implausible and leave the estimate unknown.
**Start keeping warm** is also unavailable when the last reported temperature
is below 60 °C or unknown, or when the kettle is in standby. This uses the
latest status, not a fresh measurement at the instant the kettle receives
the command.

The boil target and keep-warm duration are stored in Home Assistant only.
Changing them sends nothing to the kettle; they are used when you press
**Boil**. **Start
keeping warm** uses the configured duration and requires it to be at least
1 minute; **Stop** cancels active keep-warm as well as heating. The owner
confirmed 60 °C as the minimum on one kettle. In one standby test at 66 °C,
the kettle rejected standalone start. Automatic keep-warm after heating is
unaffected by the standby restriction. **Boil** is unavailable while the
kettle reports heating; it is available again in keep-warm, ready or standby.
While **State** is `off_base`, Boil shows a "not on its base" error and
sends nothing to the kettle. An unknown position does not block Boil; the
kettle itself refuses to heat without a seated jug. If the kettle rejects
the boil command, the integration wakes it and sends the boil once more.
Any other failed command shows an error and is not retried.
An acknowledgement confirms a reply, not necessarily a change of state:
at 59 °C, one acknowledged start did not enter keep-warm. Check the state
after starting.

On the owner's kettle, a three-minute keep-warm cycle counted down and
reported three minutes again after completing naturally; manual Stop
reported zero instead. In ready, the sensor displays zero if the reported
value is known, while `reported_minutes` retains the kettle's value. This
display was verified after a complete cycle on the owner's kettle.

### Changing the kettle name

Edit **Kettle name** on the device page, or call `text.set_value` explicitly.
The value is the literal `AP_ssid` from discovery, not the joined Wi-Fi network
name. No `AK_` prefix is added or removed. Use 1–32 UTF-8 bytes of printable
text without leading/trailing whitespace; this is a byte limit, not a character
limit. The backend rejects oversized names rather than truncating them.

The entity needs both a connection and a readable name. Startup, reconnection
and explicit refresh each send one discovery probe, also used for a missing
water level. Discovery replies must reach HA within the kettle's broadcast
domain or through a suitable relay; TCP connectivity alone is not enough.
Unrelated status entities keep working when name discovery fails.
When **Network segment** is **Routed**, no probe is sent: the entity shows
the last verified name with `cached: true`, and an edit is refused with an
error before anything is sent, because the read-back could not arrive.

One edit sends one API 45 request and requires a matching API/serial `C8`
plus exact discovery read-back after a one-second settling interval. Only
the verified name is displayed. Failure may follow an applied write: the text
becomes unavailable until a successful explicit refresh, so refresh with
`homeassistant.update_entity` before deciding on another change. There is no
automatic retry, restoration or periodic name polling. The config-entry title,
IMEI and entity identities are unchanged. The integration's
device-registry name follows each verified non-empty kettle name, so entity
display names follow it too. A manual HA device-name override is preserved;
when discovery has no name, the last known registry name is retained. This is
a local HA metadata update and never sends another command to the kettle.

#### Checking the kettle's real name

The **Kettle name** entity is the only HA value read from the kettle. It shows
the name returned by the kettle's latest discovery reply, never the typed
text. After an edit it changes only when the kettle acknowledged the write and
the following read-back returned exactly the requested name; otherwise the
entity becomes unavailable.

- To read the name again without writing, call `homeassistant.update_entity`
  for the Kettle name entity (Developer tools → Actions). This explicit
  refresh writes nothing and sends one discovery probe.
- For an independent check, look at the name in the AppKettle app. Close it
  again afterwards, because other kettle clients can interfere.
- The device name shown in HA is not a device reading: the integration's
  registry name is a copy of the last verified kettle name, and a name you
  enter in the device settings (`name_by_user`) is stored only in HA and is
  never sent to the kettle. Only editing **Kettle name** renames the kettle.

The 32-byte limit is an integration policy, not the firmware maximum. Names
are not added to the optional protocol journal.

For the published integration version, use one of the installation methods
above. Use the development bundle only when manually verifying integration
changes that depend on unreleased `aioappkettle` changes.

### Boil water limit

A full boil can make water boil over from a nearly full kettle; on the
owner's kettle this happened at 100 °C but not at lower targets or while
keeping warm. The limit is the kettle's own reading for the largest amount
of water you consider safe. Measure it once, separately from the
water-level calibration:

1. Fill the kettle with exactly the largest amount that may still be boiled
   at 100 °C without boiling over.
2. Open **Settings → Devices & services → AppKettle → Configure** and choose
   **Measure boil water limit**.
3. Place the kettle on its base, wait until the water is still and confirm.

Home Assistant waits up to 20 seconds for a settled level and stores it;
nothing is sent to the kettle. If the kettle is disconnected, off its base or
the level does not settle, the step is shown again with an explanation and the
previous limit stays. The limit is a raw level, so it works without a
calibration and is not changed by recalibrating; **Boil water limit** shows it
and, when calibrated, its volume. It belongs to the kettle and is stored in
`/config/.storage/appkettle_<IMEI>_boil_limit`. **Reset boil water limit**
deletes it after confirmation; the calibration stays.

Until a limit is measured, full boils are not checked. Once measured, while
**Max safe water level for boil enabled** is on (the default), a boil to
100 °C from the **Boil** button or `appkettle.boil` is refused, without
sending anything to the kettle, when:

- the settled level is more than 20 above the measured limit (the reading
  noise when refilling the same amount); **Boil** is then unavailable while
  the boil target is 100 °C, and
- the level is unknown or still settling (fail-safe): off the base,
  right after placing the kettle, while the water is moving, or while
  disconnected. The error explains what to do.

The level is settled when the readings of at least 5 seconds differ by at
most 20; the median is used. Readings change about every second after
placing the kettle and about every 15 seconds while heating or in standby, so
settling can take up to two readings. Lower targets, Stop, Start keeping warm
and Standby are never blocked. Only turning the switch off or resetting the
limit lifts it; the action has no override.

The limit only covers commands from Home Assistant. The kettle's own button
and the vendor app can still start a full boil. It is a convenience
safeguard, not a safety device: keep the kettle supervised.

To be notified, trigger an automation on **Water above boil limit**. After
placing the kettle the sensor changes from unknown to on, so do not require
`from: "off"`. After a Home Assistant restart or integration reload the level
retained by the base also settles to on; `after_placement` stays false until
the kettle has been lifted, so the condition below avoids a repeated alert:

```yaml
triggers:
  - trigger: state
    entity_id: binary_sensor.kettle_water_above_boil_limit
    not_from: unavailable
    to: "on"
conditions:
  - condition: template
    value_template: "{{ trigger.to_state.attributes.after_placement }}"
actions:
  - action: notify.notify
    data:
      message: >-
        Kettle: level {{ state_attr(trigger.entity_id, 'stable_level_raw') }}
        is above the boil limit {{ state_attr(trigger.entity_id, 'limit_raw') }};
        full boil blocked.
```

## Actions

`appkettle.boil` heats with explicit values, for example in an automation:

```yaml
action: appkettle.boil
data:
  config_entry_id: YOUR_CONFIG_ENTRY_ID
  target_temperature: 80
  keep_warm: 10
```

`target_temperature` is 40–100 °C; `keep_warm` is 0–30 minutes (0 = off).
A target of 100 °C is subject to the [boil water limit](#boil-water-limit).
Use it only with water in the kettle and under supervision.

The Wi-Fi name, MCU firmware version and nominal power come from API 33 over
TCP. The power interpretation matches the rating on one kettle and still
needs verification on other models; it is not a live measurement. The Wi-Fi
module version is not decoded. The
device-registry firmware version comes from discovery and is distinct: its
last known value is retained and updated only when a discovery reply is
needed as a water-level fallback. Without that reply a new device has no
discovery firmware version. Information-read failures do not make status
entities unavailable. The MAC address is not shown because the kettle is
not known to report it.

## Water-level calibration

The kettle reports its water level as an uncalibrated number, so the water
volume stays unknown until you calibrate it. Open **Settings → Devices &
services → AppKettle → Configure** and follow the wizard. You need a measuring
jug and cold water. The wizard asks you to confirm, one after the other, an
empty kettle and a total of 250, 500, 750, 1000, 1250, 1500 and 1700 ml (the
official maximum). Before each confirmation, place the kettle on its base and
wait until the water is still; do not boil during calibration.

If the kettle does not answer, is off its base, needs reseating or the
reading is not higher
than for the previous amount, the same step is shown again. The calibration is
saved only after the last step; closing the wizard earlier keeps the previous
one. Volumes above 1700 ml are extrapolated. Calibration uses the discovery
probe, so Home Assistant must be in the same network segment as the kettle
and receive its broadcast reply (see [Network requirements](#network-requirements));
the wizard repeats this before the first step. When **Network segment** is
**Routed**, **Recalibrate** is refused before any step; **Reset calibration**
remains available.

The calibration belongs to the kettle, not to the integration entry. It is
stored in `/config/.storage/appkettle_<IMEI>` (for example
`appkettle_000-00000-abcd`) and is part of Home Assistant backups. Removing
and re-adding the same kettle reuses it. **Configure** opens a menu with
**Recalibrate**, **Reset calibration** (when a calibration exists) and the
[boil water limit](#boil-water-limit) steps; the reset deletes the file after
confirmation and sends nothing to the kettle.

While the state is **Re-seat kettle**, raw level and volume are unknown:
the owner's kettle reported different levels before and after reseating
without a water change. The reason is unknown. Hiding and recovery after
reseating were verified on the owner's kettle.

## Data updates

The integration keeps one TCP connection open and receives pushed status,
without periodic polling. On the tested firmware, updates commonly arrive
about once per second while values change, and about every 15 seconds when
idle; this is observed behaviour, not a guaranteed update interval.

**Connected** is on once valid status is received from the base. Removing the
kettle from the base changes **State** to `off_base` but leaves **Connected**
on. About three minutes later the base reports standby; **State** stays
`off_base` until the kettle is seated again, and the `state_code` attribute
shows the raw code `2`. A closed connection, failed request or 45 seconds
without valid status turns it off and makes live device entities
unavailable. The integration loads even if the base is offline, so this
diagnostic still shows off.
It cannot distinguish a power failure from a network outage.

### Restarting Home Assistant

The base reports the same standby code for a kettle that is seated and idle
and for one that was lifted more than about three minutes ago. After a
restart the integration therefore cannot tell from the first standby status
where the kettle is, and readings stay unknown until it is lifted and seated
again or starts heating.

To avoid this, **On base** remembers the last position, however long Home
Assistant was down. Standby continues with that position and shows
temperature and volume from the next status. When **On base** was
unavailable or unknown, the position is not reused. Temperature and volume
themselves are never restored. A lost connection to the kettle keeps the
position too. If the kettle is lifted, the base reports off base first, so
the remembered position is corrected; if it was lifted more than about three
minutes before the connection returned, readings may come from an empty base
until the kettle reports another state.

Reconnection is automatic after 5, 10, 20, 40 and then at most every 60 seconds;
receiving valid status resets that backoff. Only connection establishment and
read-only status/discovery requests are retried, never heating or other
commands. Command acknowledgements do not replace status readings, and status
pushes continue to update entities while a command awaits its acknowledgement.
The response-time diagnostic shows the latest TCP connection establishment
time, not the age of a push or continuously measured latency.

The kettle accepts only one TCP client at a time. Disable the integration
entry before using the original app or a capture script, and re-enable it
afterwards. Unloading the entry or shutting down Home Assistant closes the
socket and cancels reconnect attempts.

## Data and privacy

### Optional multi-day protocol journal

**Protocol logging** (German: **Protokollaufzeichnung**) is a diagnostic
switch that is disabled in the entity registry and off by default. Ordinary
users need not enable it. It observes the integration's existing connection:
it sends no heartbeat, extra status request, heating or configuration command.
Unlike normal debug logging, it records unchanged status pushes as well as
transitions so that status intervals and session failures can be analysed.

For an owner-approved 3–4 day baseline after installing a release containing
this feature:

1. Open **Settings → Devices & services → AppKettle → your device**.
   Find the disabled **Protocol logging** entity, enable it in its entity
   settings, then turn the switch **on**. Do not run a competing diagnostic
   script or kettle client.
2. Use the kettle normally and safely. The switch's `log_file` attribute
   identifies the journal. By default it is
   `/config/appkettle_diagnostics/<entry-id>/protocol.jsonl`; the actual
   location follows HA's config directory.
3. After 3–4 days, turn the switch **off** and wait for it to show off.
   This flushes and closes the journal. Share `protocol.jsonl` and every
   retained `protocol.jsonl.1` through `.4`, not just the last line.
   Do not share unrelated Home Assistant logs.
4. Keep the switch off; optionally disable its entity again. Files are
   retained for analysis and must be deleted manually when no longer needed.

The explicit opt-in survives an integration reload or HA restart; each start
has a new capture ID. Turning the switch off persists the disabled state.
The switch remains usable when the kettle is disconnected. Recalibration
preserves the logging option. Recording does not automatically stop after
four days, and there is no automatic upload, agent monitoring or scheduled
analysis: request analysis when you are ready.

Each record contains a UTC timestamp, monotonic clock, capture/session IDs
and selected connection/status/request metadata. It excludes host, IMEI,
SSID, raw frames and response content. Temperature and usage timing can still
be private, so review files before sharing. Raw monotonic values are only
comparable within one capture; do not treat a HA restart as a kettle fault.

Files rotate at 5 MiB with four backups (about 25 MiB per entry). The oldest
data may be overwritten before four days during heavy activity; retention
is a size bound, not a promised time window. File I/O runs outside the event
loop through a bounded queue. `events_lost` markers mean the capture is
incomplete. File failures stop recording, turn the switch off, expose its
`error` attribute and write an HA error log; inspect that error before retrying.
An abnormal HA/process shutdown can leave the final stop marker absent.

Analysis compares session lengths, status gaps, disconnect reasons, command
timeouts and HA restarts. Stable baseline operation without heartbeat can
show that it was unnecessary in the observed conditions; it cannot prove
that it is never needed. Failures alone do not prove a missing heartbeat.
A controlled heartbeat comparison requires a separate explicit decision;
logging neither starts such an experiment nor changes the 45-second status
watchdog.

### Stored integration data

The integration processes only data needed to control the kettle:

| Data | Where it is kept |
| --- | --- |
| Host (IP address or DNS name), IMEI and last verified kettle name | Config entry of Home Assistant |
| Water-level calibration | `/config/.storage/appkettle_<IMEI>`; kept when the entry is removed |
| Boil target temperature, keep-warm time, heating estimate power | Home Assistant entity state |
| Temperature, water level, on-base state, kettle state, firmware version, Wi-Fi network name, resolved IP address, response time | Home Assistant entity states and history (recorder) |
| Explicit protocol-logging opt-in | Options of the config entry |
| Selected protocol events, only while opted in | Rotating local JSONL files; manual deletion |

The kettle measures water temperature, water level and whether it stands on
its base; the integration has no other sensors. Data travels only between
Home Assistant and the kettle on your local network. The integration sends no
telemetry and contacts no cloud or other service. Diagnostics and logs redact
the host, IMEI, Wi-Fi name and router details.

To delete the data, remove the integration entry (see **Removal**): Home
Assistant then deletes the config entry, its options and the entities. Recorded
history follows your recorder settings (`purge_keep_days`). The kettle itself
cannot be reset or wiped by this integration.
Optional protocol journal files are not removed with the entry; delete that
entry's journal directory manually when you no longer need it.
The water-level calibration is kept on purpose so that a reinstalled
integration reuses it. To delete it, choose **Configure → Reset calibration**
before removing the entry, or delete `/config/.storage/appkettle_<IMEI>` while
Home Assistant is stopped.

### Checking the network setup

Setup does not check your network. To confirm the isolation you declared:

- Put the kettle in an isolated network and configure the router or firewall
  to deny its internet access over IPv4 and IPv6, as applicable. Block both
  inbound internet traffic and outbound internet connections; do not expose
  its TCP port 6002 through port forwarding.
- Allow the Home Assistant host to initiate TCP connections to the kettle on
  port 6002 and allow return traffic. Block other clients, including guests
  and other devices in the same segment, from reaching the kettle. Keep
  necessary local network services, such as DHCP, available.
- If discovery or calibration is needed, allow the required UDP 15103
  broadcast traffic between Home Assistant and the kettle. Discovery replies
  stay in the kettle's segment; routed setups need a broadcast relay or Home
  Assistant in the same segment. TCP control can use a fixed address or DNS
  name across routed segments. See [Network requirements](#network-requirements)
  for the complete port table.
- Check the firewall policy and logs for blocked internet and unwanted local
  access, and confirm local control still works. Review the rules after
  network or firmware changes. DNS blocking of one name alone is not enough.

[AppKettle Revival's protocol notes](https://github.com/narthexfire/appkettle-revival/blob/main/docs/protocol.md#12-the-vendor-cloud)
report that its kettle attempted to contact `query.jingxuncloud.com` and that
the service did not answer when checked. We have not independently verified
this traffic or the service's current state; its address and availability
may change. Block internet access generally rather than relying on that
hostname or a previously observed address. The integration itself uses the
local network, but cannot control the kettle's own network traffic.

## Known limitations

- Only kettles that have already joined a Wi-Fi network are supported;
  Wi-Fi pairing (provisioning) is not implemented.
- Status pushes, Boil and Stop have been observed on one kettle running firmware
  0.4.9. The persistent integration and other commands still need live testing.
- Kettles are discovered only when you start setup; Home Assistant does not
  announce new kettles automatically.
- The kettle answers the discovery probe only with a broadcast in its own
  subnet. When the kettle is in another subnet than Home Assistant, naming
  and calibration are blocked, even with a UDP broadcast relay; the last
  verified name stays visible. The discovery firmware and a missing-level
  fallback may stay unknown; API 33 device information and TCP status do not
  depend on UDP broadcasts.
- Only one controller can be connected to the kettle at the same time.

## Troubleshooting

- **Cannot connect**: check the IP address and that TCP port 6002 is reachable
  from Home Assistant; close the original app.
- **Wrong device** or the log message *Device at … is not kettle …*: the host
  or DNS name points to another kettle; correct it with **Reconfigure**.
- **Cannot identify**: the device at this address answers but reports no IMEI;
  check that the address belongs to an AppKettle.
- **Texts in English or an empty dialog** after an update: reload the browser
  page (the frontend keeps the old translations). Entity names follow the
  server language under **Settings → System → General**.
- **Re-seat kettle** while the base display shows `000` after switching the
  base on (state code 1): lift the kettle and set it back. Without this, the
  kettle turns to Standby after about a minute.
- **State unknown**: the kettle reported an undocumented code. Note the
  `state_code` attribute of **State** (also in diagnostics) and report it.
- **The kettle refused to start boiling (reply `0002`)**, or the kettle
  beeps three times and returns to Ready one to two seconds after a start:
  check that the kettle is seated correctly and pour water out below the
  MAX mark. On the owner's kettle both reactions occurred only with water
  clearly above MAX and stopped after the level was lowered; the reply code
  itself is undocumented. Error messages follow the server language.
- Enable debug logging:

  ```yaml
  logger:
    logs:
      custom_components.appkettle: debug
      aioappkettle: debug
  ```

- Download diagnostics from the device page; host, IMEI, Wi-Fi name and
  router details are redacted.

## Removal

Delete the integration entry under **Settings → Devices & services**, then
remove it in the Marketplace or HACS (or delete `custom_components/appkettle`)
and restart.
The kettle's calibration file remains (see **Data and privacy**).
