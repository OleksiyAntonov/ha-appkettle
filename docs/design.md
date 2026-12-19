<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# AppKettle integration — Design

| Item | Value |
| --- | --- |
| Document | Architecture and detailed design |
| Version | 0.1 (draft) |
| Author | Oleksiy Antonov |
| Requirements | [requirements/index.md](requirements/index.md) |

## 1. Context

The AppKettle is a Wi-Fi kettle whose manufacturer no longer exists. It
offers an unauthenticated local protocol: TCP port 6002 for commands and
status, UDP port 15103 for discovery. The integration replaces the original
app with local Home Assistant control (STK-001..003) and adds no service
between Home Assistant and the kettle (NFR-SEC-001).

## 2. Architecture

Two layers, following the Home Assistant Core rule that device I/O lives in a
separate PyPI library (NFR-MNT-003). The `aioappkettle` rows summarise the
library for context; the library is designed, specified (`FR-LIB`,
`NFR-PERF-002`) and verified in its own
[repository](https://github.com/OleksiyAntonov/aioappkettle).

| Component | Responsibility | Requirements |
| --- | --- | --- |
| `aioappkettle.frame` | Wire-frame encode/decode/split | FR-LIB-001 |
| `aioappkettle.across` | Across frame build/parse, checksum, status block decoding | FR-LIB-002, FR-LIB-004, SR-002 |
| `aioappkettle.client` | Persistent single-reader TCP session, pushed status, locked requests, error mapping; standalone short exchanges | FR-LIB-002, FR-LIB-004, FR-LIB-005, FR-LIB-009, SR-002..005, SR-008 |
| `aioappkettle.address` | Host validation and normalisation (IPv4 or DNS name) | FR-LIB-010 |
| `aioappkettle.discovery` | UDP broadcast and unicast probe (host name resolved per probe), reply parsing, `deviceStatus` base flag and raw level | FR-LIB-003, FR-LIB-006, FR-LIB-010, SR-012 |
| `aioappkettle.calibration` | `VolumeCalibration`: raw level to millilitres, storage format | FR-LIB-008 |
| `aioappkettle.models` | Frozen `KettleStatus` / `KettleInfo`; unknown = `None` | SR-006 |
| `appkettle.config_flow` | Acknowledgement (`user`), discovered-kettle `pick`, `connection`, reconfigure step with `save_unreachable`, IMEI check; recalibration options flow | FR-INT-001, FR-INT-002, FR-INT-008, FR-INT-011..013, FR-INT-016, FR-INT-021, FR-INT-022, UI-001..006, SR-010 |
| `appkettle.coordinator` | Push publishing, 5–60 s reconnect backoff, connection/explicit status and metadata reads, calibrated volume, debug log of status changes | FR-INT-003, FR-INT-005, FR-INT-007, FR-INT-010, FR-INT-014, FR-INT-017, FR-INT-024, NFR-PERF-001 |
| `appkettle.sensor` / `entity` | Read-only entities from entity descriptions, device information and estimated heating time | FR-INT-004, FR-INT-014, FR-INT-015, FR-INT-017, FR-INT-029 |
| `appkettle.binary_sensor` | Enabled Connected diagnostic; remains available/off while disconnected. Enabled On base sensor restored after restart | FR-INT-020, FR-INT-030 |
| `appkettle.button` | Command buttons, available only while connected; diagnostic Reconnect button | FR-INT-007, FR-INT-023, SR-003, SR-004 |
| `appkettle.number` | Local boil settings, restored within range, never sent | FR-INT-018, SR-001, SR-008 |
| `appkettle.services` | `appkettle.boil` action with schema validation | FR-INT-019, SR-008 |
| `appkettle.diagnostics` | Redacted diagnostics | FR-INT-006, FR-INT-015, NFR-SEC-002 |
| `appkettle.protocol_log` / `switch` | Default-disabled local JSONL journal; bounded rotating files, opt-in persistence and queue/writer lifecycle | FR-INT-025, FR-LIB-018 |

### Passive protocol journal

FR-INT-025 consumes the optional FR-LIB-018 queue, not a second socket or
packet capture. The diagnostic switch is initially disabled and off.
Enabling opens the file in HA's config directory on an executor, attaches
the bounded event queue and starts one background writer. Events include
unchanged status pushes, which the normal change-only debug logger omits.
Stopping detaches before draining and closes the file; unloading stops the
writer while retaining the user's opt-in for restart. Recalibration and
switch updates merge entry options rather than discarding one another.
File failures disable the actual writer and are visible in HA's error log
and the switch attributes; they do not change the device session.

The journal records selected metadata, never raw transport content or
device/network identity. It has UTC/monotonic timestamps and capture/session
IDs, an explicit heartbeat-disabled marker and the configured status timeout.
It rotates at 5 MiB with four backups; queue overflow is explicitly marked.
Missing start/stop markers, rotation, overflow, errors or HA restarts limit
the usable observation window. The normal 45-second valid-status watchdog,
reconnect backoff and command policy remain unchanged.

The optional multi-day baseline is post-release support analysis, not a
release criterion. Recording does not establish a heartbeat benefit or a
required heartbeat interval. No periodic heartbeat is added by this feature.
See the
[capture workflow](user-guide.md#optional-multi-day-protocol-journal).

```mermaid
flowchart LR
    subgraph HA["Home Assistant"]
        CF["config_flow.py"]
        CO["AppKettleCoordinator"]
        SE["Sensor entities"]
        CE["Buttons, numbers, boil action"]
        DG["diagnostics.py"]
    end
    subgraph LIB["aioappkettle"]
        CL["AppKettleClient"]
        FR["frame.py"]
        AC["across.py"]
        DI["discovery.py"]
    end
    K["AppKettle kettle"]
    CF --> CL
    CO --> CL
    SE --> CO
    CE --> CO
    DG --> CO
    CL --> FR
    CL --> AC
    CL -- "TCP 6002" --> K
    DI -- "UDP 15103 broadcast" --> K
```

Source: [diagrams/architecture.mmd](diagrams/architecture.mmd).

## 3. Protocol

The authoritative RFC-style
[protocol implementation profile](https://oleksiyantonov.github.io/aioappkettle/protocol.html)
is maintained with `aioappkettle`, which implements the wire format, commands,
status and discovery. It separates library choices, observations and
third-party reports and links its sources. The integration uses that library;
it does not implement a separate protocol (NFR-MNT-003).

### 3.3 Discovery (implemented, layout observed)

The probe `Probe#YYYY-MM-DD-HH-MM-SS-1` goes to UDP 15103, either as a
broadcast (`async_discover`) or to one configured kettle
(`async_probe_host`). The reply is ASCII text separated by `#`
with at least seven fields, for example (identifiers replaced):

```text
GD0-00000-abcd#123456##0.4.9#&&1#0000#{"devRouter":"example-net","AP_ssid":"AK_Example","serialNumber":"0","power":"2400","deviceStatus":"00020000006400000000"}
```

| Field | Meaning |
| --- | --- |
| 0 | Device identifier, the protocol's `imei` (observed `GD0-NNNNN-xxxx`, not a numeric GSM IMEI; `xxxx` matched the last two MAC bytes) |
| 1, 2, 4, 5 | Unknown; not decoded |
| 3 | Firmware version |
| 6 onwards | JSON: `devRouter` (joined Wi-Fi network), `AP_ssid` (the kettle's own access point name), `serialNumber` (`"0"`), `power` (probably rated watts), `deviceStatus` (20 hex digits, meaning open) |

`parse_discovery_reply` decodes fields 0 and 3, takes the Wi-Fi network name
from `devRouter` and keeps the JSON object unchanged; anything else is
rejected with `AppKettleProtocolError`, and empty fields become `None`
(FR-LIB-006, SR-006). Field 0 must be a non-empty printable ASCII token
without spaces.

The kettle answers every probe, unicast or broadcast, with a broadcast from
port 15103 to port 15103 of its own subnet. Both
`async_discover` and `async_probe_host` therefore bind port 15103 and return
no result when it is busy; an ephemeral port would never receive the reply.
Without a UDP broadcast relay, replies only arrive when HA is in the kettle's
broadcast domain ([constraints](requirements/constraints.md)). A process-wide
lock allows only one probe at a time, and the sockets ignore probe datagrams;
the unicast probe
also accepts only datagrams from the probed host.
`AppKettleClient.async_get_info` rejects replies whose IMEI differs from the
configured one.

Only the base flag (byte 1 non-zero) and raw level (big-endian bytes 6–7)
are decoded from `deviceStatus` (FR-LIB-006). The raw level is not in
millilitres and requires user calibration (section 4.4).

Discovery replies are solicited; TCP status is pushed on an open session.
The integration uses a persistent connection with a 45 s valid-status
watchdog, not a guaranteed push cadence or session lifetime.

## 4. Dynamic behaviour

### 4.1 Setup

```mermaid
sequenceDiagram
    actor U as User
    participant F as Config flow
    participant C as AppKettleClient
    participant K as Kettle
    F-->>U: Acknowledgement step, both boxes unticked
    loop Until both are ticked
        U->>F: Isolated network, accept risks
        F-->>U: acknowledgement_required (no kettle contact)
    end
    F->>K: One discovery broadcast (UDP 15103), listen 5 s
    K-->>F: Replies (same broadcast domain only)
    opt New kettles found
        F-->>U: Pick step: IMEI (IP), optional
        U->>F: Kettle or empty (manual entry)
    end
    F-->>U: Connection step, prefilled from the pick
    U->>F: Host (IPv4 or DNS name) and IMEI
    F->>F: normalize_host, invalid_host on error
    F->>F: Set unique ID (IMEI), abort if configured
    F->>C: async_read_imei()
    C->>K: Open TCP connection (resolved address), KeepConnect
    K-->>C: First frame with the kettle's IMEI
    C->>K: Close connection
    C-->>F: Reported IMEI or error
    alt Same IMEI
        F-->>U: Create entry with the unresolved host
    else Error
        F-->>U: Form with cannot_connect, cannot_identify, wrong_device or unknown
    end
```

The host is stored as entered (normalised), never as the resolved address.
`asyncio.open_connection` resolves a DNS name on every connection and the probe
resolves it before sending (FR-LIB-010), so after a DNS change a reload or HA
restart is enough; operating-system resolver caching can delay it. Discovery
replies are broadcast to the kettle's own subnet, so the pick step only works
when HA shares that broadcast domain; otherwise it is skipped. The IMEI check
uses TCP instead (FR-LIB-011): after `KeepConnect`, every frame the kettle sends
carries its own `imei` field (the request contains none, so it is not an echo).
`async_read_imei` therefore works across routed segments and sends no Across
request.

Entry setup seeds the base position before the first connection (FR-INT-030).
Standby (code 2) carries no position, and the library keeps the position only
in memory, so a new client after a restart would otherwise drop all standby
readings until the kettle is re-seated. `_restored_on_base` reads the stored
state of the On base binary sensor (`RestoreEntity`) by its unique ID; HA
saves it on stop, on entry unload and every 15 minutes. The last `on`/`off`
state is passed as `AppKettleClient(on_base=...)` (FR-LIB-004) regardless of
its age: an idle kettle is rarely moved, and lifting it or re-powering the
base reports code 0 or 1, which replaces the seed. The library keeps the
position across reconnects for the client's lifetime. The restored value
seeds the client only; the sensor and all readings come from the next
status.

### 4.1a Identity at every connection

Every `_Session` records the IMEI reported in each frame. Command sessions,
status reads and the persistent session verify it: when the first Across frame
after `KeepConnect` reports another IMEI or none, `async_ready` raises
`AppKettleIdentityError` before any request is written; a later frame with
another IMEI ends the persistent session (SR-013). The coordinator treats this
like a lost connection (Connected off, entities unavailable, SR-012 backoff)
and logs one error per episode naming the host, the configured and the
reported IMEI, with a hint to use Reconfigure. Decode errors of foreign frames
are skipped as before.

Reconfiguration offers only the host; the IMEI is the unique ID and cannot be
changed (FR-INT-022). It is available whether or not the entry is loaded. A new
host that cannot be reached keeps the form open with `cannot_connect`; it is
saved only when *Save even if unreachable* is also ticked, so a kettle can be
moved to another segment before it is reachable from HA again (FR-INT-002);
its identity is then checked at the next connection (§4.1a). Invalid hosts, a
device without IMEI and a different IMEI are never saved. When the loaded
entry's session is connected and the entered host equals its host or resolves
to its current address, the session's reported IMEI is used, so validation
opens no competing socket (SR-005).

### 4.2 Status push

The current integration calls `async_connect` once, then API 36 and API 33 for
startup status and device information, and one discovery probe for the literal
kettle name. The same reply supplies a missing water level only when the kettle
is neither off base nor awaiting re-seat; no second probe is sent.

Before the probe the coordinator classifies the network segment (FR-INT-028).
The kettle answers a probe with a broadcast in its own subnet, so the reply
reaches HA only when HA has an address in that subnet. The coordinator
compares the IPv4 address of the current session (`client.remote_address`,
for a DNS host the resolved address) with the subnets of all adapters from
HA's `network` integration (`async_get_adapters`). Disabled adapters are
included because a broadcast reaches any interface in the subnet. The result
is `local`, `routed` or unknown; unknown blocks nothing, so behaviour is
unchanged when either address is missing. A relay does not change the result:
the check is offline and predictable rather than a reachability test. While
`routed`, no probe is sent; the name entity shows the last verified name
stored in the config entry (`kettle_name`, falling back to the device name of
entries created earlier) with `cached: true`, name edits raise
`routed_segment_name` before any I/O, and the options flow aborts calibration
with `routed_segment`. Storing the name updates only the entry data, which has
no update listener, so no reload is triggered.
`_PushSession` owns the only reader; it publishes
every valid API 36 block immediately and separately resolves the current
request's future when the API matches. Kettle-side push serials are independent
of request serials, so other replies are matched by API, not serial; API 45
additionally requires the matching request serial. A status push
can satisfy a status read but never a command acknowledgement. Requests and
multi-step boil sequences share the client lock. An explicit refresh reuses
the same socket and reads status/metadata; no periodic refresh is scheduled.
Pushes received during API 33 or discovery take precedence over the earlier
status read.

On EOF, socket/protocol failure, request cancellation or 45 seconds
without valid status, the session is invalidated and live values are cleared.
A command without a reply in time fails only that command while status still
arrives, so a following Stop is sent at once (SR-003); the library discards
the late reply and sends the same command again only on a new session.
Only valid status resets the watchdog; keep-alive or unrelated frames do not.
Connected is off and live device entities are unavailable. A reconnect timer
waits 5, 10, 20, 40, then at most 60 seconds; fresh status resets it to 5.
Reconnect establishes the session and reads status/metadata only: it never
replays commands. Startup while offline still loads the entities. Unload and
HA shutdown cancel the timer/task and reader and close the socket.

**Historical polling sequence**, retained to document the pre-push design;
it is superseded by the policy above and is not the current integration flow:

```mermaid
sequenceDiagram
    participant CO as Coordinator
    participant C as AppKettleClient
    participant K as Kettle
    loop Every 90 s
        CO->>C: async_check_connection()
        C->>K: Open and close TCP connection
        Note over CO: Connection error raises UpdateFailed, entities unavailable
        CO->>C: async_get_status()
        C->>K: Connect, KeepConnect, wait for first Across frame
        C->>K: Across API 36
        alt Status reply
            K-->>C: Status block
            C-->>CO: KettleStatus
        else Any AppKettleError
            C-->>CO: Error, data UNKNOWN_STATUS, warning logged once
        end
        C->>K: Close
        CO->>C: async_get_info()
        C->>K: UDP probe to port 15103
        K-->>C: Discovery reply (or none)
        C-->>CO: KettleInfo, or error keeps last values
        CO->>CO: Update device registry sw_version
        CO->>CO: Volume from raw level and calibration (FR-INT-017)
    end
```

#### Editable kettle name (FR-INT-026, FR-LIB-019)

`text.py` exposes a configuration text entity with the literal discovery
`KettleInfo.name`, without prefix rewriting or optimistic state. The library
decodes discovery as UTF-8; existing strings above the write limit remain
readable. Startup, reconnection and explicit refresh read it once, sharing
that reply with the optional water-level fallback. Missing discovery disables
only the name entity, not usable TCP status; disconnect clears the name.

An explicit edit validates printable non-empty text without edge whitespace
and 1-32 UTF-8 bytes before any connection. The coordinator uses the library's
shared validator and `async_set_name`; only that operation's identity-checked,
exact read-back updates the entity. It sends API 45 once with prefix `0100`
and content `04`, the byte count and literal name. A matching API/serial `C8`
is followed by one discovery probe after a one-second settling interval,
under the same client lock. There is no automatic retry or restore.

A failure is translated and clears uncertain name state; an explicit read-only
refresh can recover it without repeating the write. The config-entry title,
IMEI and entity identities do not change. A verified non-empty kettle name
updates the integration-provided HA device-registry name on startup, refresh
and successful edit. HA's separate `name_by_user` override is preserved, and
a missing name does not erase the last known registry value. This updates
local HA metadata only and sends no kettle command. Names stay out of library
debug logs and protocol events. The 32-byte limit is an application policy,
not the firmware maximum.

### 4.4 Water-level calibration

The raw level from the discovery reply is not in millilitres and the sensor is
not known to be linear, so the owner calibrates each kettle with the options
flow (**Configure**, FR-INT-016). The wizard requires a loaded entry, asks
for an empty kettle and then 250, 500, 750, 1000, 1250, 1500 and 1700 ml
(`CALIBRATION_VOLUMES_ML`), and sends one discovery probe per confirmation
(SR-012). A missing reply, needs re-seat, a kettle off its base or a reading
not above the
previous point keeps the same step. Only after the eighth point are the
pairs (`[[raw, ml], …]`) stored and the entry reloaded; closing the wizard
earlier keeps the previous calibration.

The calibration is stored per kettle in a Home Assistant `Store`
(`calibration_store.py`, FR-INT-027) under `.storage/appkettle_<IMEI>`, with
`imei`, `points` and `updated_at`. It is loaded at setup and passed to the
coordinator; a file for another IMEI or with invalid points is ignored with a
warning. The integration defines no `async_remove_entry`, so the file
survives removal of the entry. The options flow opens with a menu
(Recalibrate, Reset when a calibration is stored, Measure boil water limit,
Reset boil water limit when one is stored); the resets delete their file
without kettle traffic. Because the options do not change, the plain
`OptionsFlow` schedules the reload itself after a calibration; the boil limit
steps apply the limit to the running coordinator without a reload.

`VolumeCalibration` (FR-LIB-008) interpolates linearly between neighbouring
points, clamps below the empty point and extrapolates along the last segment
above 1700 ml. The coordinator converts the raw level of the current status
push/read first; otherwise, only when the status temperature confirms a
seated position and the kettle is not in needs re-seat, it may use the
same explicit refresh's discovery reply. Unknown position does not qualify
for discovery fallback.
An older discovery level is never used for a new push. Without a valid
calibration, off the base, in needs re-seat or with unknown position the
volume is unknown; on disconnect live sensors are unavailable. The raw level
is a diagnostic sensor disabled by default.

### 4.3 Commands (FR-INT-007, FR-INT-018, FR-INT-019)

The ready-state keep-warm sensor displays zero when a reported value is known;
its `reported_minutes` attribute retains that value. Unknown remains unknown.
An acknowledgement alone does not prove the requested state transition.

The buttons boil, stop, keep-warm start and standby call the client once per
press. Boil uses the configuration numbers for the target temperature and
keep-warm time; start keep-warm uses that same time and rejects zero before
connecting. Its button is unavailable below 60 °C or when temperature is
unknown; the coordinator checks the latest reported temperature before
invocation and after reconnect. This is not an atomic measurement at device
execution, and does not change automatic keep-warm after a boil.
The button and direct invocation are also blocked when the latest status is
standby; this is rechecked after reconnect. The library independently requests
status before 4A inside its session lock and its standby or temperature
rejections are translated; the translation is covered by automated tests.
Stop cancels heating or active keep-warm. The former stop keep-warm entity is
removed from the entity registry on setup. The numbers are
stored in Home Assistant only, restored within range after a restart and
never sent on their own (SR-001). The action `appkettle.boil` takes explicit
values and a config
entry. All command buttons, including Stop, are unavailable while
disconnected (SR-003); the diagnostic Reconnect button, available only while
disconnected, skips the backoff and
sends only `KeepConnect` (FR-INT-023). A
user command may establish the session once if disconnected, but commands are
never retried. Subsequent state comes from push, not a post-command refresh.
Each status that differs from the previous one on the session is logged at
debug level with its decoded state, raw state code and readings; unchanged
pushes are not logged (FR-INT-024).
The same reader continues publishing temperature while a command awaits its
ACK. A command NACK is reported without discarding a healthy session; a
timeout/cancellation closes it before another request can use a late ACK.
For a boil NACK with reply data, the translated error includes the raw reply
and advises checking that the kettle is seated correctly, water is
detected and the water level is not above the MAX mark. On the owner's
kettle, starts with water clearly above MAX were refused with reply `0002`
or stopped heating after one to two seconds without an error code. This
troubleshooting hint does not claim that the undocumented reply code has a
known meaning.

**Historical short-session command sequence** (pre-push integration), retained
for reference. Current integration commands reuse the persistent socket and
do not perform the final refresh; standalone library calls still use short
sessions:

```mermaid
sequenceDiagram
    actor U as User or automation
    participant E as Button or boil action
    participant CO as Coordinator
    participant C as AppKettleClient
    participant K as Kettle
    U->>E: Press boil or call appkettle.boil
    E->>E: Schema range check (action, SR-008)
    E->>CO: async_boil(target, keep_warm)
    CO->>C: async_boil(target, keep_warm)
    C->>C: Range check before connecting (SR-008)
    C->>K: Connect, KeepConnect, wait for first Across frame
    C->>K: API 36 (status)
    alt Off base
        C-->>CO: AppKettleCommandRejectedError
    else On base or position unknown
        opt Not heating or keeping warm
            C->>K: API 41 (wake)
            K-->>C: Acknowledge C8
        end
        C->>K: API 39 (target, keep warm)
        K-->>C: Acknowledge C8, or NACK
        opt NACK
            C->>K: API 41 (wake), API 39 once more (FR-LIB-005)
            K-->>C: Acknowledge C8, or second NACK raises error
        end
    end
    C->>K: Close; timeouts are never retried (SR-004)
    alt Failure
        CO-->>U: HomeAssistantError command_failed
    end
    CO->>CO: Request refresh
```

Diagram sources:
[setup-sequence.mmd](diagrams/setup-sequence.mmd),
[poll-sequence.mmd](diagrams/poll-sequence.mmd),
[command-sequence.mmd](diagrams/command-sequence.mmd).

## 5. Concurrency and resource policy

- The kettle serves a single TCP client. `AppKettleClient` serialises requests
  with an `asyncio.Lock`. Explicit `async_connect` enables the persistent
  reader and socket; repeated connects reuse it. Standalone calls still use
  short sessions. Never open a second TCP reachability socket while connected
  (SR-005, NFR-PERF-001); the config flow's separate client still uses the
  byte-free reachability check before an entry is running.
- `PARALLEL_UPDATES = 0` on all platforms; only the library owns network I/O.
- Handshakes and whole request sequences are bounded by `asyncio.timeout`
  (10 s); the reader uses a separate 45 s valid-status deadline
  (NFR-PERF-002). It buffers at most 64 KiB of incomplete framing.
- Disable the entry before using the original app or capture tools, as the
  integration now deliberately occupies the client slot until unloaded.

## 6. Error handling and safety mechanisms

| Mechanism | Requirement |
| --- | --- |
| Command entities call the library only from an explicit action; no restore, resume or startup actions | SR-001 |
| Library profile restricts supported requests and excludes Wi-Fi, configuration and firmware APIs | SR-002, FR-LIB-012 |
| `async_stop` has no state precondition; the integration offers it while connected | SR-003 |
| No retry loops in client or entities, except the library's single wake-and-retry after a rejected boil (FR-LIB-005); errors surface as `HomeAssistantError` | SR-004 |
| Lock plus one persistent connection and reader; standalone exchanges release their socket | SR-005 |
| Acknowledgement step before any client is created; texts claim no technical check | SR-010, SR-011 |
| Optional status fields; lost session clears live readings and turns Connected off | SR-006, FR-INT-005 |
| Connection/explicit refresh uses KeepConnect, API 36, API 33 and conditional water-level discovery; no periodic polling; one probe per confirmed calibration point | SR-012 |
| No Wi-Fi or firmware configuration APIs implemented | SR-007 |
| Range validation (40–100 °C, 0–30 min) in the client before connecting, in the action schema and in the number limits | SR-008 |
| Loopback-only test servers, mocked clients | SR-009 |
| `async_boil` refuses a 100 °C target before any traffic while the boil water limit is on and measured and the settled level is more than 20 above it or not settled; Boil is unavailable only when measured above | SR-015, FR-INT-031 |

Exception mapping:

| Library | Config flow | Coordinator |
| --- | --- | --- |
| `AppKettleConnectionError`, `AppKettleTimeoutError` | `cannot_connect` | Connected off, live values cleared/unavailable, reconnect scheduled |
| Any `AppKettleError` from `async_get_status` | not called | data `UNKNOWN_STATUS`, disconnected, warning logged once |
| Boil `AppKettleCommandRejectedError` with reply content | not called | `HomeAssistantError` `boil_rejected` with reply hex and translated seating/water/MAX-level check; never retry/refresh |
| Other `AppKettleError` from a command | not called | `HomeAssistantError` `command_failed`; never retry/refresh |
| Other `AppKettleError` | not raised (reachability only) | Discovery failure logs debug and retains identity; session failure disconnects |
| Unexpected exception | `unknown` (logged) | propagates |

Initial setup starts with the `user` step, which shows two unticked
checkboxes, `isolated_network` and `accept_risks` (`ACKNOWLEDGE_SCHEMA`).
Unless both are `True`, the step is shown again with the base error
`acknowledgement_required` and the user's choices as suggested values; no
client is created, so the kettle is not contacted (FR-INT-011, FR-INT-012,
SR-010). After both are confirmed the flow moves to the `connection` step
(host, IMEI). The confirmations are not stored: only flows that passed the
step can create an entry, and reconfiguration does not repeat it
(FR-INT-013). A future discovery step must route to the `user` step before
`connection`. Texts exist in English and German; a test keeps the
translation keys complete (NFR-I18N-001).

The config flow validates identity with `async_read_imei` over TCP using
`KeepConnect`, reusing the entry's connected session when applicable
(FR-LIB-011, FR-INT-022). An existing entry
loads even if the kettle is offline or unreadable: Connected shows off, device
measurements are unavailable and only the local settings and Stop remain
usable (FR-INT-010). If another controller occupies the single-client slot,
the session cannot become healthy until it is released.

## 7. Data model

`KettleStatus`: `state` (`KettleState`: off_base, standby, ready, heating,
keep_warm, unknown), `temperature_c`, `target_temperature_c`,
`water_level_raw` (uncalibrated, not millilitres),
`keep_warm_remaining_min` — each `None` when unknown. The config entry stores
`host` and `imei`; the IMEI is the unique ID and device identifier.

`KettleDeviceInfo` contains the API 33 `wifi_ssid`, `mcu_version` and
`rated_power_w` (the nominal rating, not a live measurement).
`KettleInfo` is the discovery reply, containing `imei`, `host`,
`firmware_version`, `wifi_ssid`, `on_base`, `water_level_raw` and `details`.
The coordinator publishes `AppKettleData` with `status`, the last known API 33 `info`,
`response_time_ms` (last TCP connection establishment time, unknown while
disconnected) and, from the current push/read only, `water_level_raw` and
`volume_ml`, plus `stable_level_raw` and `stable_volume_ml`. An explicit
refresh may use its own discovery reply as fallback. `_build_data` feeds every
raw level to `StableLevelTracker` (`water_limit.py`, monotonic clock): an
unknown level resets it; the value settles when samples cover at least 5 s
with a spread of at most 20 (median, using the newest sample at or before the
window start so 15 s pushes settle on the second push) and is cleared by a
reading more than 20 away. Raw levels keep the limit independent of the
calibration. The boil water limit switch is a local `RestoreEntity` setting
mirrored on the coordinator (`water_limit_enabled`). The limit itself
(`water_limit_raw`) is measured in the options flow:
`async_measure_water_limit` polls the settled level once a second for up to
20 s without kettle traffic and raises a flow error key; the flow stores it
(`calibration_store.py`, `.storage/appkettle_<IMEI>_boil_limit`) and applies
it with `async_set_water_limit` without a reload. It is loaded at setup;
`None` keeps the limit inactive. A level counts as above the limit beyond
`WATER_LIMIT_TOLERANCE_RAW` (20). Changes update listeners so the Boil button,
the Boil water limit sensor and the Water above boil limit binary sensor
follow at once (FR-INT-031, SR-015).
`placement_seen` becomes true on the first off-base or re-seat status after
setup; the binary sensor exposes it as `after_placement` so notifications can
skip the retained level that settles after a restart or reload.
The coordinator's `connected` flag is true after valid status and false on
session loss; it is not the kettle's on-base state or independent proof of
electrical power. The enabled diagnostic binary sensor has connectivity class,
translated name Connected and unique ID `<IMEI>_connected`;
it remains available while off. The calibration is not part of the config
entry (section 4.4).

The discovery firmware is kept in the device-registry `sw_version` when
previously known or returned by a water-level fallback. The API 33 MCU version
is a separate disabled-by-default diagnostic sensor and never replaces that
field. Nominal power is another disabled-by-default diagnostic sensor; the
Wi-Fi module version is not decoded. The MAC connection remains empty; the
configured IMEI is shown as the serial number. The IP address is an enabled
diagnostic sensor; Wi-Fi name
and connection time are disabled by default (FR-INT-015). Diagnostics redact
identifying fields and the Wi-Fi name.

## 8. Deployment and dependencies

- **Marketplace and HACS (now):** HA 2026.11+ installs from the built-in
  Marketplace, older releases (down to the 2026.3.0 minimum in `hacs.json`)
  from HACS; both use the same catalog entry and `hacs.json`.
  `manifest.json` declares `categories` (`appliances_cleaning.cooking`) and
  `connectivity` (`network`). Light and dark brand icons ship in
  `custom_components/appkettle/brand/`. HA 2026.9
  replaced voluptuous with probatio; the config flow falls back to
  voluptuous on older releases (NFR-CMP-001).
  The release workflow packages `custom_components/appkettle`
  as `appkettle.zip` for a tag equal to the integration version.
  `aioappkettle` is released to PyPI from its own repository through
  trusted publishing and pinned exactly in `manifest.json`; the library
  release must be on PyPI before an integration release that pins it can be
  installed. Library and integration versions are independent
  ([Versioning](versioning.md), NFR-MNT-004). Development, CI and Release
  use the locked PyPI version. Only the local `make dev-bundle` uses the
  editable sibling checkout by default; a separate non-blocking CI job
  tests the library's `main` branch.
- **Home Assistant Core (later):** submit the integration with
  `quality_scale.yaml` at Bronze or higher.
- **Runtime dependencies:** Python standard library, Home Assistant
  (Apache-2.0) and `aioappkettle` (Apache-2.0, same author), installed by
  Home Assistant from PyPI at the exact version pinned in `manifest.json`.
  The library itself has no runtime dependencies.
- **Development tools:** ruff (MIT), mypy (MIT), pytest-cov (MIT),
  markdownlint-cli2 (MIT, run with `npx`),
  pytest-homeassistant (Apache-2.0; HA 2026.11+),
  pytest-homeassistant-custom-component (MIT; older HA in the CI matrix only).
  REUSE (GPL-3.0
  and others) is only run as a separate tool and is never distributed or
  imported (NFR-LEG-004).

## 9. Verification strategy

| Level | Means |
| --- | --- |
| Unit (library) | In the `aioappkettle` repository: pytest, loopback TCP server, mocked UDP transport |
| Integration (HA) | pytest-homeassistant (locked latest HA) with a mocked client; CI matrix with pytest-homeassistant-custom-component for HA 2026.3 and 2026.10 |
| Static | ruff, markdownlint, strict mypy, REUSE lint, hassfest, HACS action |
| System | Manual test against a real kettle, only with owner approval (SR-009) |

Coverage threshold: 95 % (NFR-MNT-002).

The [traceability matrix](requirements/traceability.md) records requirement
status and verification methods. Automated checks cover status handling, retry
bounds, calibration persistence and diagnostic redaction. Manual checks cover
installation with the published dependency, base position across state changes
and restarts, saved calibration, bounded discovery and automatic recovery.
These checks do not establish measurement accuracy across the full volume range
or behavior on every firmware revision.

## Open points

| ID | Topic | Blocks |
| --- | --- | --- |
| OP-2 | Meaning of the undecoded `deviceStatus` and discovery reply fields | Automatic discovery (out of scope, FR-INT-008) |
| OP-3 | Case of the hexadecimal frame length (lowercase assumed) | FR-LIB-001 |
| OP-5 | MAC OUI or DHCP host name for DHCP discovery | Automatic discovery (out of scope, FR-INT-008) |
| OP-7 | Source of the MAC address and serial number (the discovery reply has no MAC and reports `serialNumber` `"0"`) | FR-INT-014 |
| OP-8 | Maximum session lifetime, keep-warm push cadence and behavior with another controller are not established. | FR-INT-020, SR-012 |
| OP-9 | State code 1 maps to `needs_reseat`. Water level is hidden until reseating; temperature may be available but its accuracy in this state is unverified. | FR-LIB-004, FR-INT-004 |
