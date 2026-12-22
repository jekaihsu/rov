# qysim protocols

## Multiplayer protocol v2

The host owns all physics. A server supports up to eight named rooms, each with
three pilot seats. Each seat controls exactly one vehicle; a client-supplied
`vehicle_id` never grants control over another vehicle. The SDK TCP service stays
on loopback and controls the first vehicle in the `training` room.

After opening the viewer WebSocket, send:

```json
{"type":"join","room_id":"training","name":"Pilot","model_id":"x1","resume_token":null}
```

Optional `caps` (for example `["static_once"]`) negotiates wire optimizations; see
"Optional capability: static_once". Room codes contain 1–32 ASCII letters, digits,
underscores or hyphens. Missing rooms are created. Supported model IDs are published
in `world.vehicle_catalogue`. A successful join replies:

```json
{"type":"session","protocol":2,"room_id":"training","player_id":"opaque-id","vehicle_id":"v1","resume_token":"private-token","generation":1,"is_host":true,"capacity":3}
```

When the join carried `caps`, the reply adds `"caps"` with the accepted names (empty
when all were unknown). Without `caps` the reply is unchanged.

Keep the resume token private and resend it to recover the same seat after a
disconnect. Disconnected seats remain reserved for 30 seconds. A replacement
connection invalidates the old connection's commands. Rejoining centres and locks
the controls; unlock explicitly after receiving the new session. The first pilot
is host; when they disconnect, host privileges pass to the next connected pilot.
The current host is always available as `state.room.host_id`.

Every RC packet carries a monotonically increasing integer `seq`, starting at
zero after each successful session handshake. RC heartbeat frequency should be
at least 5 Hz (the usual input stream remains 30 Hz). No valid input for 0.6 s
centres and locks that vehicle and cancels navigation. Connected local USB input
uses its existing 0.6 s watchdog instead.
After a failsafe lock, `state.input_latched` is true and `control_generation`
changes. Resynchronize controls and send a locked RC packet (`rc_lock:1`) to
acknowledge; only a subsequent explicit unlock is accepted. A delayed unlocked
heartbeat cannot automatically restart the vehicle.

```json
{"type":"rc","seq":0,"rc":{"right_ud":1600,"rc_lock":0}}
{"type":"model","model_id":"falcon"}
{"type":"operation","action":"arm","joints":[0,15,0,0],"grip":1}
```

Changing a model redeploys only the requesting pilot's vehicle in a locked state.
`{"type":"operation","action":"appearance","sticker":"none|hazard|dive|number|yx_logo|yx_stripe"}` sets the
sender's hull sticker (appearance only, shown to every viewer as `state.appearance.sticker`). `yx_logo` and
`yx_stripe` were added as optional values for the career's cosmetics; the earlier values are unchanged.
`operation` requests are handled by the vehicle's operations controller and reply
with `{"type":"operation_result","ok":true,"action":"..."}` or `ok:false` and a
`message`. Scenario changes, reset, pause and current overrides require the host.
Other vehicle commands from §2 apply only to the sender's seat. Errors are
`{"type":"error","code":"host_only|join_required|stale_input|session_replaced|invalid_command|instructor_override|controller_only","message":"..."}`.
`instructor_override` rejects a shared-scene command while an instructor supervises the room
(see the instructor section); `controller_only` rejects any non-RC message from an attached
controller bridge connection.
Clients which do not join can observe the default room but cannot issue commands.
A client that has not joined may send the optional, read-only
`{"type":"room_query","room_id":"training"}` (used by the launch menu's multiplayer screen). The reply is
`{"type":"room_info","room_id":"training","exists":true,"capacity":3,"scenario":"open_water","mission":"free_explore",
"players":[{"name":"Pilot","model_id":"x1","connected":true,"host":true}]}`; `scenario` and `mission` are omitted
when `exists` is false. The query never creates a room and never returns resume tokens. Older servers answer it with
`join_required`.

To use a USB controller on a remote pilot's computer, download a pairing JSON
with `url`, `room_id` and `resume_token` from the pilot interface, then run
`python -m qysim.qirc_bridge --config pairing.json`. This attaches to the browser's
seat via `{"type":"attach_controller","room_id":"training","resume_token":"..."}`;
the reply is `controller_session`. Keep the browser open. The bridge uses its own
RC sequence, cannot issue scenario or operations commands, and has a 0.6 s input
watchdog. The browser cannot overwrite bridge axes. Pairing files contain private
seat credentials and should not be shared. The optional original controller
requires locally installed Android Platform Tools and USB authorization.

Successful scenario/reset/pause/current/model commands reply with
`{"type":"command_result","action":"reset","ok":true}`.

Each `state` retains the original top-level fields for the receiving pilot and adds:

```text
vehicle_id       runtime ID, v1–v3 (room-local)
model_id         vehicle design ID
vehicle          selected vehicle definition and geometry offsets
operations       arm state, inspection state and shared work objects
environment      authoritative fish-school states and localized silt clouds
                 (`silt_clouds`, legacy shape); optional `silt_puffs` and `turbidity`, see §4a
tick             room physics tick
vehicles[]       every vehicle's state, plus id and owner_id
room             {id, host_id, capacity, players:[{id, vehicle_id, name, connected}]}
```

`world.vehicle` describes the receiver's model, `world.vehicle_catalogue` lists
available definitions, and `world` also carries authoritative terrain/habitat and
seed information. Render other pilots from `vehicles`, interpolate using server
time, and route the local camera/HUD to the session's `vehicle_id`. Sim time,
currents, ecology and free work objects advance once per room tick. Vehicle state,
tether, controller, camera, navigation and damage remain independent. Intervehicle
hull contacts currently use a simplified collision proxy; crossed tethers do not
simulate intervehicle knotting.

In `harbor_inspection`, the existing habitat entity list can include `kind: "harbor_tool"`.
Its existing `pos`, `yaw`, `scale`, and `variant` fields describe a lost tool on the seabed.
An accepted onboard observation uses the same category and entity ID in the photo record.

For LAN hosting use `--host 0.0.0.0`; the HTTP and viewer WebSocket listeners use
that interface, while SDK RPC remains on `127.0.0.1`. Internet deployments need
an HTTPS/WSS reverse proxy; room codes are grouping identifiers, not passwords.

Frames and units used everywhere:

* World: **NED** metres — x north, y east, z down (depth). Origin = scenario reference point on the sea surface.
* Body: **FRD** — x forward, y starboard, z down. Quaternion `q = [w, x, y, z]` rotates body → world.
* Angles on the wire are degrees unless a field name says otherwise. Speeds m/s unless suffixed `_kn`.
* To draw in three.js (Y up): `three = (east, -down, -north)` i.e. `(y, -z, -x)` of NED works with a
  right-handed scene where the camera looks along -Z = north. Any consistent mapping is fine.

## 1. SDK RPC (mock `qysea` package ⇄ server)

TCP, default `127.0.0.1:9760` (env `QYSIM_HOST`, `QYSIM_RPC_PORT`). One JSON object per line, both ways.

Request
```json
{"id": 7, "type": "sdk", "cls": "QYRovControllerManage", "method": "set_left_joystick_up_down", "args": [1600], "kwargs": {}}
```
Response
```json
{"id": 7, "ok": true, "result": <exactly what the real SDK method returns>}
{"id": 7, "ok": false, "error": "TypeError: ..."}
```

Other request types:

| type | extra fields | result |
|---|---|---|
| `ping` | – | `"pong"` |
| `state` | – | viewer state object (§3) |
| `camera_view` | optional `file_path` | `{pos, q, pose, visibility_m, silt, led, seabed_depth, obstacles, tether}` — everything needed to render a synthetic camera frame on the client. `pose` is the stored pose of a photo file (for `download_file`). |

`cls` is the real SDK class name (e.g. `QYRovRealTimeStatusManage`, `QyRovHighFreqRealTimeStatusManage`,
`QYRovNavigationManage`, `QYRovVCCMManage`, `QYRovParameterManage`, `QYRovCalibrationManage`,
`QYRovAddOnsManage`, `QYRovCheckManage`, `QYRovControllerManage`, `QYSDKInfoManage`, `QyCameraInitManage`,
`QYCameraWorkModeManage`, `QYCameraParameterManage`, `QYCameraActionManage`, `QYCameraStorageFileManage`,
`QYCameraSystemManage`). Unknown setters are accepted and remembered; unknown getters echo them.

Client-side responsibilities (things the server does not do):

* connection flags per object: `get_rov_status()` before `connect_to_rov()` →
  `{'status': 'error', 'status_code': '', 'text': 'Please connect ROV first', ...}` (real SDK text).
* `QyRovHighFreqRealTimeStatusManage.get_rov_status()` alternates `10hz`/`50hz` packets
  (send `"args": ["10hz"]` or `["50hz"]`).
* `QYCameraMediaStreamManage` (`capture_video`, `get_frame`, `get_w_h`, `show_video`, `close_video`):
  render frames locally from `camera_view`. `get_frame()` returns `(True, ndarray BGR uint8)`.
* `QYCameraStorageFileManage.download_file(camera_flag, file_path, dir_path)`: render the photo from the
  file's stored pose and write it as a JPEG named like the file into `dir_path`; `get_download_status`
  then returns text containing `successfully`.
* Connection failure to the server → return the SDK's own error shape with text `ConnectTimeout`.

## 2. Viewer WebSocket (browser ⇄ server)

`ws://127.0.0.1:8765`. The server sends JSON text frames:

* `{"type": "world", ...}` on connect and whenever the scenario or current changes (§4)
* `{"type": "state", ...}` ~30 Hz (§3)

The browser sends:

| message | effect |
|---|---|
| `{"type":"rc","rc":{"left_ud":1500,...,"rc_lock":0,"keep_depth":1,"left_switch":1,"right_switch":0,"record":0,"photo":0}}` | physical RC state (any subset of keys). Channels are PWM 1000–2000 (1500 centre, `>1500` = up/right). Buttons are levels: `rc_lock` 1=locked, `record`/`photo` 1=pressed. `left_switch` 0/1/2 = A/S/C, `right_switch` 0/1/2 = LED. Send at ~30 Hz while input changes and at least every 0.5 s. |
| `{"type":"scenario","key":"random","seed":123}` | load a scenario (`seed` optional; optional `tide_start` selects the time of tide when the scenario has a tide, see "Ocean current model"; optional `weather` sets presentation weather, see "情境天候") |
| `{"type":"reset"}` | restart the current scenario |
| `{"type":"pause","value":true}` | pause / resume |
| `{"type":"payout","metres":5}` | legacy: move the deployed length by +/− metres. Since the reel model the change is no longer instant: the reel pays out at the tender feed rate or hauls in at the motor rate until the target is reached, then resumes its previous mode (`state.tether.reel.target_length`) |
| `{"type":"auto_payout","value":false}` | legacy toggle: `true` = reel mode `auto` (constant-tension controller), `false` = reel mode `hold` (brake on, fixed length, as before) |
| `{"type":"reel","command":"pay_out"}` | optional, new: tender / reel rate command — `free` (drum turns freely; the vehicle drags tether off against bearing drag), `hold` (brake on; slips above the brake holding force), `pay_out` (tender hand-feeds tether), `haul_in` (powered haul-in with a line-pull cap; stalls against a snag), `auto` (constant-tension controller). Unknown commands are rejected with `invalid_command`. Clients send it only when `state.tether.reel` is present. |
| `{"type":"operation_mode","value":"ROV_JPN"}` | ROV_USA/JPN/CHN, UAV_USA/JPN/CHN |
| `{"type":"current","surface_kn":2,"surface_dir":90,"mid_kn":1.5,"mid_dir":100,"bottom_kn":0.5,"bottom_dir":110,"turbulence":0.2}` | override current (directions = where water flows TO, degrees from north). Speeds are clamped to 0–5 kn, `turbulence` (streamwise turbulence intensity σu/U) to 0–0.3 |
| `{"type":"shaping","throttle_curvature":60,"throttle_limit":100,"rotate_curvature":60,"rotate_limit":100}` | stick curves |
| `{"type":"remote_release"}` | force SDK remote control OFF (give control back to the physical RC) |

Input-layer RC clients also send optional `assist` (0 manual, 1 velocity, 2 position assist) and
`profile` (`cine`, `normal`, `sport`). Omitted values retain the legacy manual/normal semantics.
The viewer takes both from its fidelity profile (`viewer/fidelity.js`): the `real` preset, which is
the default for internal training builds and the acceptance baseline, sends `assist:0`
(manual, stick is thrust) with `profile:"normal"`; only the optional `assisted` preset defaults to
`assist:2`. Clients MUST omit both fields unless the received `state.assist` is an object.
A host with flight assistance never rejects a packet because of these two fields: an `assist` that
is not 0, 1 or 2, or a `profile` that is not one of the three strings (including non-string values),
falls back to `0` / `"normal"` and the rest of the packet is applied. A client may also request `station_lock: true` (a JSON boolean) only after
receiving `state.assist.station_lock_supported === true`. Only literal true enables this setting.
False, a malformed value, or omission from a complete RC packet switches it off. A partial controller
sample may omit it to preserve the viewer's setting. Other RC values must be finite numbers. Legacy hosts without `state.assist` reject string-valued RC fields,
including `profile`; the input layer does not modify physical PWM channel meanings.

Stick meaning depends on `operation_mode` (see `qysim/rc.py`); the viewer only sends raw channels.

## 3. State object (`type: "state"`)

```text
t                sim seconds            paused        bool
pos [n,e,d]      NED m                  q [w,x,y,z]   body→world
                 (d is the centre of gravity below still water; slightly negative while floating on a wave crest)
euler [roll,pitch,yaw_0_360] deg        vel [u,v,w]   body m/s
speed_kn         speed through water
thrust [6]       -1..1 per thruster (order = world.thrusters)
thrust_delivered [6]  optional. Hydrodynamic thrust / the same thruster's nominal forward bollard thrust, after
                 inflow, hull and wake losses. `state.thrust` stays the lagged force demand
                 and does not include those losses. Absent on older hosts.
health [6]       0..1 thruster health (impact damage)
rc {...}         active RC (SDK when remote_control) — same keys as the rc message, plus the
                 requested `assist` (0/1/2) and `profile` (optional additions; `state.assist`
                 reports what the controller actually applies)
remote_control   bool (SDK has control; physical RC ignored)
operation_mode   str      ctrl_mode "A"/"S"/"C"   locked bool   keep_depth bool   depth_hold m|null
battery %        (always 100 for tether-powered vehicles; see `power`)   recording bool   photos int
current_here [n,e,d] m/s at the ROV     current_kn
flow_field {seq, t, origin [n,e,d], step [m,m,m], size [nx,ny,nz], cm_s [...], tide?}   (optional, see
           "Ocean current model"; top level only, not inside `vehicles`)
flow_near  same format, finer; only with the capability `flow_near`
vessel {pos [n,e,d], q [w,x,y,z], spool [n,e,d], spool_velocity [n,e,d],
        heading_deg, roll_deg, pitch_deg, line_force_n [n,e,d]}    optional support boat (see below)
tether {nodes [[n,e,d]...], length, max_length, tension_rov, tension_spool, tension_max (N),
        warn bool, broken bool, contact_nodes, snagged_on [names], wraps {obstacle: turns}, auto_payout,
        optional additions (absent on older hosts):
        reel {mode: free|hold|pay_out|haul_in|auto, speed m/s (+ out), stalled bool,
              target_length m|null, tension_n},
        turns            net vehicle heading turns put into the tether (+ = clockwise seen from above),
        snags [{name, point [n,e,d], held bool, since s, hold_n, tension_n}]   hooked snag points,
        chafe 0..1       worst segment chafe work / provisional limit,
        working_load_n, gland_working_load_n   rated working loads behind `warn`,
        break_reason     null | "gland" | "cable" | "chafe",
        events [{t, type, ...}]   optional: last 32 solver events (see below); absent on older hosts}
```

**Optional support boat.** `world.spool` stays the nominal launch point in metres. A fixed site such
as a pen walkway can set the optional `world.fixed_spool` to true. Older messages omit this flag.
When `state.vessel` is present, `pos` is the midships design waterline origin, `q` rotates ship FRD to NED,
and angles are in degrees with heading clockwise from north. The stern fairlead `spool` is the live
first cable node in NED metres before cable rounding. Its velocity is the step-average in NED m/s.
`line_force_n` is this vehicle's cable force **on the boat** in NED newtons averaged over the last step.
Each vehicle in a room reports the same boat pose and its own line force. The next 10 ms boat step uses
the sum of active forces. Frozen vehicles and lines carried on deck or hauled in contribute zero.
The wet umbilical stays active during the suspended water check. A severed
line can still load the boat through the section attached to the fairlead.

Use `tether.nodes` directly when no vessel is supplied. Legacy hosts and recordings, pools, submerged
outlets and fixed-launch reference runs can omit `vessel`. Neither field changes pilot or SDK commands.
Presentation weather alone does not change the physical wave field.

Tether notes (since the reel / physical-stiffness model; see `docs/reference/tether-validation.md`):

* `target_length` sets the intended stop for a powered move. If the line overpowers the
  motor during retrieval, the drum can pay out even while the shorter target remains active.
  Use the sign of `speed` for actual motion. A held brake has its own holding force.
* `nodes` no longer has a fixed count: payout adds nodes at the spool end and long tethers merge
  spool-side segments. Clients must not assume 41 nodes.
* Optional `fracture` persists the break event (`t`, `where`, `tension_n`, NED `point` in metres,
  `from_spool_m` along the unstretched line at failure). Cable overload uses the peak substep segment,
  abrasion the highest wear segment. Both use its midpoint. `nodes` and `length` then describe the
  spool piece. Optional `tail_nodes` run from gland to the second free tip, `tail_length` is its rest
  length in metres. Never join these curves. A gland release has no offcut. `max_length` excludes
  lost material. The separated tail can still drag on the vehicle but cannot transmit drum pull.
  Existing hooks on either piece stay in `snags` until the local bend and load relax long enough.
* `tension_rov` and `tension_max` are the highest values of any solver substep in the tick.
* `warn` now means the rated working load is exceeded: half the breaking strength on any segment, or
  half the termination (gland) strength at the vehicle end. It used to be a fixed 250 N. The scorer
  still deducts 10 points per over-tension episode.
* `tether.events` (optional) streams the solver's recent events. Types: `tether_break` with `where`
  (`gland` / `cable` / `chafe`) and `tension_n`; `tether_snag` / `tether_snag_tightened` /
  `tether_snag_released` with `obstacle` (and `hold_n` when hooked or tightened); `reel_stall` with
  `tension_n`; `tether_twist` with `turns` (console warning beyond ±2 turns, same threshold as
  `tether_ops.twist_warning`). Clients that ignore the field keep working. The same events are also
  written into `state.log` (kinds `tether`, plus silt-out / power-trip edges as `silt` / `power`).
* `auto_payout` is `true` only in reel mode `auto`. A new host starts in reel mode `free`.

```text
events [{t, obstacle, speed, severity: touch|hard|severe, where}]   (last 12 impacts)
damage [{t, thruster, health}]
silt 0..1 (seabed silt cloud; reduce visibility). Defined as 1 − effective/base visibility at the
     vehicle (sediment share of the beam attenuation); 0 in clear water, approaches 1 in a silt-out.
turbidity {mg_l, visibility_m, c}   optional: suspended sediment (mg/L) at the onboard camera, the
     black-target visibility there (m, = 4.8 / c, no floor) and the beam attenuation c (1/m)
sensors {...}    optional: what the vehicle's own instruments report (see "Optional sensor layer")
nav {mode: IDLE|H_NAVI|V_NAVI|VCCM, nav_status, vccm, route [[n,e,d]...], route_i, target [n,e,d]|null}
score {score 0..100, elapsed, failed "", finished, current_index,
       objectives [{kind, label, point [n,e,d], radius, hold_s, done, progress 0..1, target}],
       penalties [{t, reason, points}], penalty_total}
log [{t, kind, text, stamp?}]   (last 8 lines, Traditional Chinese; optional `stamp` is wall-clock
     `%Y/%m/%d %H:%M:%S`, same form as photo `create_time` — assumed App dive-log layout)
```

Each hull contact onset can add optional fields to an entry in `events`. `material` is steel,
concrete, net, sand, mud or biofouling. `impulse_ns` is the applied normal impulse in N·s and
`speed` is the incoming surface-normal contact-point speed in m/s (the fastest point when one
obstacle is touched at several points; `impulse_ns` is then their sum). Sustained scraping on the
same obstacle counts once, and so does a slow re-touch (< 0.3 m/s) within 0.3 s of the last touch.
Optional `state.score.collisions` counts all impact onsets for this vehicle in the current world,
including those older than the 12 displayed events. The host omits it before
the first contact. A hard impact requires speed > 0.3 m/s and impulse ≥ 1 N·s. A severe impact
requires speed > 0.8 m/s and impulse ≥ 3 N·s and sets `possible_damage` to true. These thresholds
and wet contact coefficients are provisional training assumptions pending vehicle impact measurements.
While the net is loaded, optional `state.net_contact` gives the undeformed `point` and local
displacement `offset` (both NED metres). The panel relaxes when this field disappears.

### Optional `power`: tether power budget / battery

`state.power` (and each fleet entry) is an optional addition; existing fields keep their meaning.

```text
power {type: tether|battery, available_w W|null, demand_w W, thruster_w W, lights_w W,
       limited bool, scale 0..1, tripped bool, cutoff bool, lights_on bool,
       voltage_v V|null, soc %|null}
```

* `type:"tether"` (X1 and the larger catalogue vehicle): no battery and no drain. Thrusters
  (power ~ thrust^1.5), lights and a fixed electronics load share `available_w`. When the demand
  exceeds it, every thruster command is scaled by the same factor (`scale`, `limited:true`), so all
  thrusters together cannot reach their individual maxima. `tripped` (instructor `power_trip`)
  removes all thrust and lights and drops the vehicle link until reset. The legacy `battery` field
  stays at 100 so old clients see a full, non-draining value. An instructor `battery` injection on a
  tether vehicle lowers `available_w` (supply sag) instead. Once the supply model has run,
  `available_w` is the power the vehicle can actually draw at its current paid-out tether: the
  smaller of the rated budget and what the topside current limit delivers after conductor drop.
  With an intact tether within 350 m and without an injection it equals the rated budget.
  A physical break opens the conductors on that simulation tick. Available power, bus voltage
  and delivered current go to zero independently of the instructor trip latch. Propellers
  coast down. Clearing a trip does not repair the tether. Battery power is independent of tether continuity.
* `type:"battery"`: SOC integrates total supply current over pack capacity, calibrated to the legacy idle drain.
  A depleted pack cuts off. Restart requires SOC above 2% and sufficient voltage. `voltage_v` is a linear 4S estimate.
* `lights_on:false` means the lamps are unpowered even though `rc.right_switch` is on.

Additional optional fields in `power`:

| Field | Meaning |
|---|---|
| `bus_v` | Loaded vehicle input voltage (V), null before the first electrical step. At cutoff it reads the unloaded source. An instructor trip reads zero. |
| `current_a` | Total vehicle input current (A), including accessories. |
| `aux_w` | Delivered watts by camera (including recording), gimbal holding load, sensors and remaining electronics. Lamp draw is in `lights_w`. |
| `voltage_limited` | The low-voltage thrust ceiling constrained the available command. `limited` also covers branch and total input-current limiting. |

The source model uses `V = E − IR` and `P = VI`. For tether power, the effective loop resistance
is proportional to paid-out length, and below a converter derate voltage the maximum thrust falls
linearly to zero at cutoff. The provisional values keep the full budget and no derate over the 350 m
rated tether, so in normal operation only `limited` (shared budget or current limit) can appear.
For a battery, `E` is the original SOC-based `voltage_v`; there is no separate pack current limit
or thrust derate (the published propeller map stays on its nominal sheet), only a floor that keeps
the loaded bus above cutoff. All limits scale every thruster command by the same non-negative
factor, so thrust direction is preserved. When even the accessories bring voltage to the cutoff
threshold, the supply disconnects and checks the prospective accessory-loaded voltage against a
higher threshold before restarting. A tether supply also disconnects when the accessories alone
exceed the available input power. Loss of vehicle power stops arm actuation, cancels the current
recording without finalising a clip and rejects SDK camera capture commands using the existing
error response. The ambient temperature used for motor cooling, pressure drift and the SDK
temperature readings shares one depth profile (see `docs/reference/ph1-power.md`).

SDK compatibility: `QYRovNavigationManage.get_rov_data` `rov.power` keeps exactly
`{type:"battery", battery_cap_1, battery_cap_2}` for battery vehicles. Tether vehicles report
`type:"tether"` (a new value), `battery_cap_1`/`battery_cap_2` = 100 and `endurance` = 5000 (the
legacy full-charge value; a tether vehicle has no endurance limit), plus optional `available_w`,
`demand_w`, `limited`, `tripped`. Clients that only read the battery percentages keep working and
see a full supply. `get_rov_status` reports `Battery: "Left: 100, Right: 100"` and the self-test
battery flags stay healthy for tether vehicles. All wattages are provisional engineering
assumptions (X1 supply power, light wattage and thruster current are unpublished); see
`qysim/power.py` for each value's source.

### Optional `thermal` and `leak`

```text
thermal {motor_c (hottest thruster), mos_c (motor drivers), housing_c, in_water bool, dry_run_s,
         warnings [dry_run|motor_hot|electronics_hot], derated bool?, tripped bool?, scale 0..1?}
leak {detected bool}
```

A first-order model: heat follows electrical load, cooling is strong in water and weak in air.
`dry_run` is raised after 30 s of running thrusters out of water (vendor rule; the vehicle is out
of water only in a deck state, `on_deck` server-side, which current scenarios never use). Sustained
full thrust in water reaches `motor_hot` after several minutes. The optional `derated` flag and
`scale` (0–1) report thermal protection. Thrust commands are reduced uniformly before electrical
allocation as the hottest component exceeds its warning temperature, reaching zero 20 °C above that
threshold. Reaching zero latches a thermal shutdown (optional `tripped`) that holds zero thrust until
the hottest component is back at its warning temperature. In water, derating lowers the heat, so
sustained full thrust settles a little above the warning temperature without tripping. Each new
warning is also written to `log` (kind `thermal`). Thresholds are provisional assumptions.
`QYRovCheckManage.ego_self_test` now reports the modelled `temp` (housing) and `mos_temp` instead of
the constants 31 / 38 (the model starts at those values in 26 °C surface water) and `leak: 0` while a
leak is detected (1 = dry, unchanged otherwise).

### Optional `link`: simulated vehicle communications link

`state.link` (and each fleet entry) describes the *simulated* tether link between topside and
the vehicle. It is a training fault model and is separate from the simulator's own network
watchdog (0.6 s input timeout, latch and resync described above), which is unchanged.
Clients that ignore the field behave exactly as before. The link is `healthy` unless a scenario
(`Scenario.link`, server-side) or an instructor injection changes it; nothing degrades on its own.

```text
link {state: healthy|degraded|lost, phase: connected|lost|reconnecting, cause: comms|power|null,
      quality 0..1, video_lag_s, video_frozen bool, artefact 0..1, telemetry_hz number|null,
      failsafe_action: disarm|depth_hold|surface, failsafe: null|disarm|depth_hold|surface,
      failsafe_in s|null, reconnect_in s|null, rearm_required bool}
```

* `degraded`: commands still reach the vehicle. `video_lag_s` grows toward a cap (5 s at full
  severity), `video_frozen` is true during periodic freeze episodes (about 5 s every 20 s at full
  severity), `artefact` is the compression-artefact level and `telemetry_hz` the reduced telemetry
  rate (`null` means unchanged).
* `lost` (`phase:"lost"`): no command reaches the vehicle; it keeps executing the last command
  it received. After `failsafe_delay_s` (default 3 s) it applies `failsafe_action`: `disarm`
  (default; the same latched lock as the network failsafe, `input_latched` and a new
  `control_generation`), `depth_hold` (holds the depth at the moment of the failsafe) or
  `surface` (ascends through the depth-hold loop). Video is frozen and telemetry stops
  (`telemetry_hz: 0`). A loss caused by a power trip disarms immediately.
* `reconnecting`: the link has been restored and the modem re-establishes for `reconnect_s`
  (default 30 s); `state` is still `lost`. Afterwards the vehicle is locked again and
  `rearm_required` stays true until the pilot sends a locked packet and then an unlocked one.
  A `depth_hold`/`surface` failsafe keeps running until that re-arm.

Viewer presentation: `video_lag_s` is added to the video delay, a frozen link holds the last
rendered picture (onboard camera) and the last vehicle pose, and onboard telemetry read-outs are
released at `telemetry_hz`. Defaults are provisional (an open-source sub autopilot's failsafe
options and 3 s pilot-input timeout, a ~30 s reconnect figure from an earlier vehicle's vendor FAQ,
field reports of 4–5 s lag and 5 s/20 s freezes; sources in
`research_notes/感測器_揚沙_通訊/comms_and_power.md`); none are X1 measurements. SDK RPC telemetry is not affected by the simulated link.

## 4. World object (`type: "world"`)

```text
seabed_depth m
obstacles [ {type:"cylinder", name, p0 [n,e,d], p1 [n,e,d], radius, kind: pile|monopile|jacket_leg|brace|mast|...}
          | {type:"box", name, center [n,e,d], half [hx,hy,hz], yaw_deg, kind: hull|wreck|...}      (hx along heading yaw_deg)
          | {type:"wall", name, point [n,e,d], normal_deg, width, top, kind: wall|quay}          (vertical face; extends from `top` down to the seabed)
          | {type:"snag", name, point [n,e,d], radius, height, kind: snag, item: rock|boulder|debris|rope}
                                (optional: small snaggable seabed item standing on `point`; clients that do not know the type may skip it)
          | {type:"ship_hull", name, center [n,e,d], yaw_deg, length, beam, draft, top, kind: hull}   (optional, see below)
          | {type:"model", ...} ]
current {surface_kn, surface_dir, mid_kn, mid_dir, bottom_kn, bottom_dir, turbulence, tide?}
                      (turbulence = streamwise intensity σu/U; optional tide object only when the scenario
                      has one; see "Ocean current model" below)
scenario {key, name, brief, seed, visibility_m, time_limit_s, tether_length,
          biome, seabed_type, bnl_height_m, bnl_mg_l,       (the last three optional, see §4a)
          water_type,       (optional: oceanic | coastal | shelf | harbour | fresh_clear; the optical water
                            type the viewer colours the water with, loosely after Jerlov's classes; default
                            from the biome: reef oceanic, seagrass coastal, harbor harbour, fresh water
                            fresh_clear, otherwise shelf. Presentation only: physics and visibility_m are
                            unchanged; clients that do not know it use their generic water.)
          start_depth_hold, (optional bool. When true, the viewer turns depth hold on after the lock latch
                            so the vehicle stays at start_pos depth and the spawn attitude until the pilot
                            moves heave, pitch or yaw. Absent means the motors stay locked as before.
                            Presentation of the launch only; the depth loop and SDK fields are unchanged.)
          start_lamps}      (optional int 1 or 2. The LED switch (rc.right_switch) the launch starts with, as
                            a pilot switches the lamps on during a descent to a dark site. The host starts
                            rc.right_switch there and the viewer keeps it until echoed; then it is the
                            pilot's. Absent means 0, lamps off, as before.)
spool [n,e,d]         tether spool / deployment point on the surface
start_pos [n,e,d]     ROV start position (the viewer's deployment intro ends here)
catalogue [{key, name, brief}]  scenarios for a picker (includes "random")
objectives [...]      same shape as in score.objectives
thrusters [{name, pos [x,y,z] body FRD, axis [x,y,z]}]
```

Structure details (optional, added with the dressed inspection sites). Clients that only know the three
original shapes keep working: details are ordinary `cylinder`/`box` obstacles, and `kind` values they do not
know can be drawn with a default colour.

* Detail kinds on `cylinder`: `anode`, `anode_strap` (jacket legs), `transition_piece`, `boat_landing`, `j_tube`,
  `cable_protection`, `scour_rock` (buried horizontal capsules forming the rock berm round a monopile),
  `fender`, `bollard`, `toe_rock` (quays), `debris_pipe`, `bilge_keel`, `shaft`, `propeller` (ship hulls).
  On `box`: `mudmat`, `ladder`, `tyre`, `debris_block`, `deck`, `rudder`. Wrap counts (`tether.wraps`) only
  count primary members (`pile`, `monopile`, `jacket_leg`, `brace`, `mast`), not these fittings.
* `wall` with `kind:"quay"` is a harbour quay (concrete face); other walls (e.g. the training pool) keep `wall`.
* `ship_hull` replaces the old hull `box` in the hull scenarios: a flat-bottomed hull with round bilges, a bow
  taper with raked stem and a counter stern over the propeller aperture. `center` is midships on the waterline,
  `yaw_deg` the bow heading, `top` the deck (negative = above water). The exact proportions and the signed
  distance are in `qysim/world.py` (`ship_hull_params`, `ship_hull_local_sdf`) and mirrored in
  `viewer/structure_sdf.js`. The propeller, rudder and bilge keels are separate obstacles named
  `<hull name> propeller ...`, `<hull name> rudder`, `<hull name> bilge keel ...`.
* Seabed fittings taller than about 0.2 m (scour and toe rock, mud mats, tyres, blocks, pipes, cable protection)
  carry the tether snag model's `snag_hold` on the host, like `snag` items and the Korean Castle wreck; they are
  ordinary obstacles in the world message. Fittings that sit in the near-bed layer (scour and toe rock, cable
  protection, seabed debris, mud mats) and small attachments (anode straps, propeller blades) make no wake in
  the structure flow; a `ship_hull` gives the box-like lee shelter of its hull envelope.

### 4a. Sediment and turbidity (optional fields)

The host simulates thruster-induced silt (`qysim/silt.py`): each thruster jet is followed along its
world axis, eroding the bed only above the seabed type's critical shear, and the sediment is carried
as mass-conserving Gaussian puffs that settle by grain class, drift with the current and spread.
All coefficients are provisional (see `docs/reference/silt-validation.md`).

```text
world.scenario.seabed_type   fluff | mud | silt | sand | gravel | rock   (rock never erodes)
world.scenario.bnl_height_m  e-folding height of a near-bed turbid layer (0 = none)
world.scenario.bnl_mg_l      extra suspended sediment at the bed from that layer, mg/L
state.environment.silt_puffs [[n, e, d, sigma_h, sigma_v, peak_mg_l], ...]   up to 64, strongest first
state.environment.turbidity  {seabed_type, c_water, k_m2_per_g, bnl_height_m, bnl_mg_l}
```

A client may reconstruct the concentration anywhere as the sum over puffs of
`peak * exp(-(dn²+de²)/(2 sigma_h²)) * (exp(-dd²/(2 sigma_v²)) + exp(-dd_img²/(2 sigma_v²)))`, where
`dd_img` is measured from the puff's mirror image below the seabed, plus
`bnl_mg_l * exp(-altitude / bnl_height_m)`. Beam attenuation is `c = c_water + k_m2_per_g * C`
(C in mg/L = g/m³) and black-target visibility is `4.8 / c`. `c_water` is `4.8 / visibility_m`.
`silt_clouds` keeps its old keys (`pos`, `strength` 0..1, `radius`, `age`, `source`) for the strongest
24 puffs. Clients that ignore the new fields keep working.

### Optional flight assistance

RC packets may include `assist` (0 manual, 1 ground velocity, 2 ground position
hold) and `profile` (`cine`, `normal`, `sport`). Each packet defaults to 0 and
`normal` when omitted; unsupported values (wrong type or out of range) use those defaults
without rejecting the packet. Internal USB samples
and attached controller bridge packets merge axes into the selected assistance
settings instead of reverting omitted metadata. Complete browser RC packets keep
the documented manual defaults. SDK remote control
and active navigation bypass assistance. Depth keeping retains vertical priority.
A/C interpret velocity in heading-aligned horizontal coordinates; S uses body axes.
For the existing level 2 assist, all translation sticks must be within 0.02 and ground speed below 0.05 m/s to
capture a position. Any translation stick outside that threshold releases it.
The simulator currently assumes bottom lock only at 0.1–100 m bottom altitude
with finite ground velocity. Outside this window assistance falls back to manual,
clears history, and reacquires only when the simulated lock is valid again.
This common simulated window is provisional: it is not a calibrated model of
any vehicle's sensor, bottom material, DVL drift, or hardware loss-of-lock policy.
That window is the ideal-sensor path. With the default realistic sensor layer the lock
comes from the DVL model instead (see "Optional sensor layer"), and position and velocity
feedback use the DVL-derived estimates rather than truth.
Lock, failsafe, disconnect and remote takeover clear assistance history.

`state.assist` contains `level`, `profile`, `holding`, `limited`, `speed_limit`
([surge, sway, heave], m/s) and `yaw_rate_limit` (degrees/s). `limited` reports
requested motor saturation including coupled translation/attitude demands.
It cannot guarantee position holding in currents exceeding available thrust.
Translation force demand is capped at the same per-axis authority as manual full
stick; assistance never increases motor limits. Integral and reference histories
rotate with the control frame so their world direction remains consistent.
`profile` reports the requested valid profile even in manual/locked mode.
Manual thrust control remains the default, on the host and in the viewer's `real` fidelity
preset, and is compared byte-for-byte against its frozen pre-assistance implementation. Velocity and position assistance are
optional simulator features, not claims about real vehicle defaults.

**Optional horizontal station lock** is independent of the velocity profiles below. The simulator
only offers this mode with the realistic sensor layer. Ideal sensors do not advertise it or use
physics truth to hold station. It applies to a local pilot at `assist: 0` with a fresh bottom fix. It captures the estimated
north/east position when both decoded horizontal commands first reach zero, even at speed.
Translation input on either horizontal axis clears the target and uses manual thrust immediately.
Yaw and depth changes do not release the target. A lost fix clears both the target and the
accumulated correction, and reacquisition at neutral captures a new point. During a short gap that the
sensor still reports as `coasting`, the loop does not steer on the stale sample. It keeps the push it had
learned against a steady stream and returns to the same point with the next echo, unless the estimated
position moved more than 0.5 m or the pilot used a horizontal stick meanwhile. Pilot lockout,
motor lock, navigation, failsafe, takeover and higher assist levels suppress this loop.
It uses the same allocator and power limits. Neither the SDK API nor SDK control behavior changes.

`state.rc.station_lock` echoes the requested setting. Read `state.assist.station_lock` for the
actual state. The older `state.assist.holding` flag still refers to level 2, not this loop.

| Value | Meaning |
|---|---|
| `off` | Disabled or superseded by another mode |
| `pilot` | Horizontal command active, manual thrust |
| `waiting` | Stale sample. No feedback until the next echo, a learned steady push stays on |
| `lost` | No usable fix, manual control |
| `holding` | Position loop active, including braking and return travel |
| `limited` | Position loop active, requested motor demand exceeds nominal authority |

Neither active state confirms the vehicle has stopped. Power, thermal and fault limits can reduce
available thrust further. These gains and the simulated loss policy are provisional.

Profile parameters scale with vehicle specifications rather than a model ID:

| Profile | Speed / nominal axis vmax | Acceleration / (authority / effective mass) | Jerk / acceleration (s⁻¹) | Yaw / nominal wmax | Stick exponent |
|---|---:|---:|---:|---:|---:|
| cine | 0.30 | 0.10 | 12 | 0.30 | 2.0 |
| normal | 0.52 | 0.35 | 20 | 0.50 | 1.5 |
| sport | 0.70 | 0.90 | 30 | 0.75 | 1.0 |

Yaw acceleration is bounded to the profile yaw limit per second. Existing RC
curvature/limits apply before the profile exponent. The S-curve reference integrates
bounded jerk and acceleration; a velocity PI with nominal still-water drag feedforward
produces force. Integration during velocity tracking waits for settling to avoid
learning command transients; position holding may integrate persistent current error.
Both integrators are bounded and frozen when motor allocation saturates.

Still-water acceptance bounds (optional assistance, not hardware specifications):
cine reaches 90% forward speed and brakes below 0.05 m/s within 2.0 s;
normal within 1.2 s for each, at most 0.6 m braking, at most 5% overshoot and
less than 3 cm reverse travel; sport reaches 90% within 0.9 s and brakes within
1.0 s. Cine is slower than normal, which is slower than sport. These bounds do
not guarantee performance under contact, tether loading or arbitrary attitude.
All vehicle parameters, especially unmeasured model-specific values, remain
provisional; see `docs/reference/real-rov-research.md`.

## Optional sensor layer

Every measurement a consumer reads passes through `qysim/sensors.py`: the flight controller (heading,
depth and position hold), the SDK autopilots and dead reckoning, SDK telemetry and `state.sensors`.
The realistic layer is the default. `QYSIM_SENSORS=ideal` in the server environment (or
`Simulator(sensor_config=SensorConfig(ideal=True))`) turns every imperfection off; that path is compared
byte-for-byte with a frozen copy of the pre-layer engine (`tests/test_sensors.py`). All values below are
provisional and labelled with their sources in `qysim/sensors.py`; none is an X1 measurement.

`state.sensors` (optional; clients must tolerate its absence):

```text
ideal bool              true when imperfections are off (values are then truth)
heading deg 0-360       estimated heading (gyro + magnetometer fusion, steel deviation)
roll, pitch deg         optional attitude estimates including acceleration-induced tilt
depth m                 pressure depth (thermal and zero offsets, density setting, pressure of a passing wave,
                        2 mm quantisation, noise)
altitude m|null         altimeter: nearest echo in a 25 deg cone; null = no echo or blind zone
altitude_blind bool     true when the nearest echo is inside the 0.3 m blind zone (realistic layer only)
range m|null            forward echo sounder, same cone model; range_blind as above
dvl {status: locked|coasting|lost, reason: null|too_high|too_low|slope|vegetation|silt|aeration|mud|
     pool|range|fault|window|net|tilt, altitude m|null, ground_speed_kn kn|null (null while lost)}
pos_est [n,e,d]         dead-reckoned position (DVL velocity rotated at ping time, horizontal fix frozen while lost,
                        reset to the GPS fix at the surface)
realigned_t s|null      time of the last "yaw re-aligned" jump of the heading estimator
faults [kind]           active instructor sensor faults
```

Fixed-rate instruments retain fractional sampling time between ticks. Adaptive DVL ranging sets
a minimum interval after each ping from its latest altitude. Each valid body velocity is rotated
with the attitude estimate at that sample. Dead reckoning holds the resulting earth-frame
velocity between pings. DVL altitude is axial, inferred from opposing slant returns on a locally
planar bottom with at least three valid beams. Pressure depth accounts for the actual water
density and the configured sensor conversion density. See `docs/reference/ph1-sensors.md`.

On these estimates the vehicle flies the loops of `qysim/stabiliser.py`. A stick is a rate command (with
`keep_depth` the vertical stick is a climb rate). When yaw, pitch or heave is released the vehicle brakes
first and then holds the heading, pitch or depth where it stopped, so `depth_hold` follows the measured depth
until the climb has ended. Fields and channel meanings are unchanged, and the ideal path keeps the earlier law,
in which the vertical stick moves the set-point. See `docs/reference/real-flight.md`.

Existing fields keep their meaning: `pos`, `q`, `euler`, `vel`, `speed_kn`, `current_here` and
`current_kn` remain physics truth (they drive rendering and replay). The viewer's real fidelity preset
shows `state.sensors` instead of them; the `truthTelemetry` fidelity item (exceeds the real vehicle, on in
`assisted`) restores the truth presentation. Position and velocity assistance require DVL bottom lock:
while `dvl.status` is `lost` the controller falls back to manual exactly as with the old window.

SDK telemetry with the realistic layer (shapes unchanged): `Depth`, `Compass`, attitude `Yaw`, the
50 Hz quaternion and depth, the 10 Hz velocity, latitude/longitude and yaw, and `get_rov_data` /
`get_navigation_status` / `init_dr` positions use the estimates above. `Accessories_Status.DVL_Status`
is `"OnLine"` while bottom lock holds and `"OffLine"` while it is lost; `QDVL`/`MicroDVL` speeds read
0.0 while lost. `Altitude`/`Distance` read the echo sounders, with the maximum range (100 / 50 m) for
no echo and 0.3 for an echo inside the blind zone. `get_rov_data.dvl` adds optional `velocity_valid`
(bool) and `lock` (status string), sets `position_valid` false while lock is lost, and reports per-beam
slant ranges (0.0 for a beam without return). Pitch and roll come from the same attitude estimate as
the quaternion. The rate loop and 50 Hz gyro share the yaw gyro bias. The depth controller damps on
a vertical rate fused from pressure depth and vertical acceleration. DVL-based waypoint control suspends
horizontal guidance while lock is lost: it holds the segment's target depth and the held heading, does not
advance waypoints, and a pilot stick input still cancels a station hold. USBL and UQPS continue to report
offline. Video delay and compression artefacts use the existing camera and link settings (X1 暫定).

Scenarios may name `water` (`salt` default, `fresh` for the pool) and `seabed_type`
(`sand`, `mud`, `rock`, `pool`; default from the biome). The depth sensor's density setting defaults to
the site's water.

## Optional campaign layer

Rooms may publish `state.campaign`: `chapter`, `index`, `node`, `status`,
`objective`, `dialogue` (bounded radio history), `completed`, `rewards`, `results`,
`checkpoint`, `unlocks` (earned vehicle/sticker IDs), `next_story`, and `chapters`. Existing clients can ignore this entire field.
Each `chapters` entry carries `id`, `title`, `requires`, `placeholder`, `outline`, `category`
(`prelude`, `story`, `incident` or `course`) and `order`. The list is sorted by category (in that order)
and then by `order`.
`next_story` is the id of the first playable, unfinished `story` chapter (or `null`): a client that
auto-starts the campaign must use only `story` chapters. `incident` chapters are standalone drills that
start only through an explicit `campaign_start` with their `chapter` id. A `prelude` chapter (the new-game
cold open, `cold_open`) likewise starts only through an explicit `campaign_start`; it is never `next_story`
and does not unlock or require any story chapter. Clients that do not know the category can ignore it.
The default is idle; existing mission modes and SDK semantics are unchanged.

Internal instructor-authored courses use IDs prefixed with `custom_`. For these courses
`state.campaign.instructor` carries the title, weighted percentage score, threshold verdict
(`passed`), and reached/total objective counts (`done`, `total`). During a beat it includes
`target` (kind, NED point, radius in metres, points) and `lines` by language in radio/hint/reminder order.
The host checks position, shutter evidence and simulation time. Each beat advances on success or expiry.

Host-only operation actions (reply: `operation_result` with `ok` and `action`):

* `campaign_start`: optional `chapter` (default `prologue`), `course` (default false), `resume` (default false; starts at the saved checkpoint in a freshly loaded scene).
  Loads the chapter scene and the existing mission engine; unavailable/locked chapters fail.
* `campaign_advance`: acknowledges the current dialogue only. Cannot bypass a condition.
* `campaign_skip`: ends the run; skipping the prologue unlocks the first assignment without a rating/reward.
* `campaign_restore`: optional `save` containing local `completed`, `rewards`, `results`, `checkpoint`.
  Accepted only outside an active run. This is local training progress, not trusted competitive entitlement.

Only the starting host's vehicle satisfies tutorial conditions; mission objectives use the
existing shared mission engine. All pilots receive the same narrative state. Seat reconnects
retain the room instance. `course:true` runs the same script without dialogue pauses.
A viewer stores local progress in its existing `rov.*` preferences and exports results as JSON.
Campaign files reserve nullable `voice` on dialogue nodes for later audio assets.

## Optional instructor preview (T17, draft)

Internal installations may set `QYSIM_INSTRUCTOR_CODE` in the server environment.
Unset/empty disables the instructor feature entirely: every `instructor_join` is refused
(`invalid_command`, "instructor authentication failed"), including one with an empty or
missing code. It does not turn authentication off. Never put the code in URLs, source files,
reports or logs. Use WSS on untrusted networks. Open
`/instructor/instructor.html`; an optional `?ws_port=8792` selects a nondefault WS port.
Steam backend packaging excludes the instructor directory.

An instructor sends `{"type":"instructor_join","room_id":"training","code":"<private>"}`.
The room must already exist. Successful authentication replies
`{"type":"instructor_session","room_id":"training"}` and streams the existing
fleet state without reserving a player or vehicle. No additional state fields are
required. Credentials are not echoed. A pilot connection cannot become an instructor.
An authenticated instructor connection accepts only `type:"instructor"` messages:

* `action:"inject"`, `kind:"thruster"|"battery"|"current"|"visibility"|"freeze"|"tether_snag"`,
  or a sensor fault `kind:"compass"|"depth_sensor"|"dvl"|"altimeter"` (realistic sensor layer only;
  rejected with `ValueError` when the host runs ideal sensors). Sensor faults change only what the
  vehicle measures: `compass` adds up to 60 deg of deviation (strength x 60) treated as a strong
  anomaly, `depth_sensor` drifts the reading by strength x 0.02 m/s and snaps back on expiry, `dvl`
  forces loss of bottom lock, `altimeter` makes each ping a false short echo or a dropout with
  probability = strength.
  Optional `tether_snag` lays the cable around the nearest wrapable cylinder with the existing
  scenario `_prewrap` helix (turns ≈ 0.75 + strength). It is not a new force model; on expiry the
  wrap is left for the student to clear (or a scene reset). Rejected when no suitable pile is nearby.
  optional `vehicle_id:"v1"`, `strength:0..1` (default 1), `duration` (0 < seconds <= 3600,
  default 10), `index` (thruster index, default 0).
  Thruster strength reduces existing health; battery strength reduces existing charge.
  Current and visibility affect the **whole room** through existing current/scene parameters.
  Current strength maps to a 0..4 kn **surface** speed: the existing layer profile is multiplied (its
  shape, shear and bed layer are kept; still water ramps in a 1 : 0.8 : 0.4 profile) and the change
  follows a raised-cosine ramp. Optional `ramp_s` (30..120 s, default 60) sets the ramp time and
  optional `rotate_deg` (-180..180, default 0) turns all layers over the ramp like a turning tide.
  On expiry or cancel the profile ramps back over the same time.
  Visibility retains at least 0.1 m. Other overrides restore saved values on expiry.
  Overlapping overrides of the same kind/scope are rejected.
  Optional `cancel_start` (finite simulation timestamp) instead restores and ends the active
  injection matching `kind`, `vehicle_id` and its exact `start`; other overrides are untouched.
  A stale/nonmatching timestamp is rejected. Omit it to retain normal injection behavior.
  Freeze uses the individual simulator pause while the room override clock keeps advancing.
* Optional vehicle-system kinds (same `vehicle_id`, `strength`, `duration`, `cancel_start` rules,
  per-vehicle scope; see the optional `link`, `power`, `thermal`/`leak` state sections):
  `video_delay` (adds `strength` × 5 s of video lag, no freezes), `video_freeze` (holds the video),
  `link_degrade` (degraded link with severity `strength`), `comms_loss` (link lost; on expiry the
  reconnect starts), `power_trip` (all thrust, lights and the link drop and the vehicle disarms
  immediately; on expiry power returns and the link reconnects), `leak` (leak alarm, self-test
  `leak: 0`) and `overheat` (adds `strength` × 50 °C to motor and driver readings). `comms_loss`
  accepts optional `failsafe` (`disarm`|`depth_hold`|`surface`), `failsafe_delay` and `reconnect`
  (0..600 s) for that injection only. `freeze` remains a physics pause, unrelated to `video_freeze`.
  On a tether-powered vehicle a `battery` injection lowers the supply power instead of a charge.
* `action:"pause", value:true|false`; `action:"reset"`; `action:"scenario", key:"..."`.
  Reset archives assessment evidence and clears overrides.
* `action:"return", vehicle_id:"v1"` redeploys the model locked at its normal start.
* `action:"reference"`, optional `vehicle_id`, `phase` (`descent`, `transit`, `hover`,
  `orbit`, `dock`), `reference` containing optional NED `target`, `path_start`,
  `heading` degrees, `depth`, `distance`, `speed_min`, `speed_max` in SI units.
  Optional `limits` supplies both `still` and `current`, each with positive tolerances
  `path`, `heading`, `depth`, `hover`, `distance`, `speed`.
* `action:"report", vehicle_id:"v1"` returns `type:"training_report"`, `report` and
  prior `archive` reports. Other successes reply `type:"instructor_result", action, ok:true`.

While a supervisor is connected or an override is active, pilot commands that change the
shared scene are rejected (`instructor_override`): `scenario`, `reset`, `pause`, `current`,
`model`, and the operations `campaign_start` (it reloads the scene) and `mission_mode`.
Everything a pilot does to their own vehicle keeps working: RC, `payout`, `auto_payout`,
`operation_mode`, `shaping`, `remote_release` and all other operations (arm, photos,
`campaign_advance`, `mission_photo`, ...). The instructor's credentials never grant an SDK seat.
Existing clients omitting this entire optional extension retain their current behavior.

Evidence is sampled at 1 Hz of unpaused simulation time, only while a supervisor is connected
or an override is active; an unsupervised room records nothing. Each vehicle keeps its most
recent 3600 samples and the archive keeps the newest 16 reports. Reports retain a five-phase
matrix, split by current/no-current samples, with RMS, min/max, outside-tolerance
fraction and provisional green/yellow/red assessment, plus command variance,
zero crossings, reversals, collisions, tension, wraps, completion and trajectory.
Reports optionally include `supervision: {phase, reference, active, world}`. `reference` is keyed
by vehicle ID; `world` contains the supervised room’s existing obstacle/objective descriptions
(the initial unauthenticated world can belong to another room). `active` contains the public
injection fields (`kind`, `vehicle_id`, `scope`,
`strength`, `start`, `end`, `reaction_s`, optional thruster `index`), never saved originals or controls.
Use report `elapsed` as the simulation clock for countdowns; refresh reports to observe expiry,
other instructors and resets. Clients must tolerate this field being absent.
Empty phases remain null. References default to deployment location/depth, current
heading, zero stand-off and speed 0..0.5 m/s; instructors should explicitly set them.
Path error measures distance to the finite reference segment in the horizontal plane.
Grades use both RMS and outside-time fraction; all limits are **暫定** and require
company baseline flights. Reaction means first changed control packet after injection,
not a validated successful recovery. Completion/failure automatically archives a report;
reset archives interrupted dives. JSON, CSV and browser print-to-HTML/PDF are available.

### Optional debrief / replay annotations (G6)

Training review uses the existing offline replay document (`format:"qysim-replay-2"`) plus
optional metadata. Clients that ignore the new fields keep today's behaviour.

* Top-level or per-clip optional `debrief`:
  `{version:1, events:[{kind,t,detail,...}], notes:"...", seek_lead_s:5, injections:[...]}`.
  `events` may be precomputed; if omitted the viewer/host derive markers from frames.
  `injections` mirrors public instructor injection rows (`kind`, `start`/`t`, `vehicle_id`) so a
  recording can mark instructor injects without embedding credentials.
* Event `kind` values: `instructor_inject`, `collision`, `tether_warn`, `tether_snag`,
  `tether_break`, `silt_whiteout`, `dvl_lost`, `comms_loss`, `objective_done`, `penalty`.
  Jumping to a marker seeks to `max(clip_start, t - seek_lead_s)` (default lead 5 s).
* Frames may optionally include the existing live fields `sensors` and `link` (same shapes as
  `state`). Present → student debrief view can show delayed/sensed readings; absent → legacy
  truth-only frames still play. Debrief god-view may contrast `pos` / `current_*` with `sensors`
  when both exist. Debrief viewpoints are an instructor tool and are **not** fidelity items; the
  UI must label god-view as non-student imagery.
* A `training_report` may be converted into a minimal replay (`qysim.debrief.report_to_replay`)
  whose `clips[0].frames` are the 1 Hz trajectory samples; `debrief.events` carries the markers.
* Printable debrief HTML (browser print-to-PDF) includes score, event list, optional screenshots
  and instructor notes. Visible strings stay in the debrief `STRINGS` tables. Instructor codes are
  never written into reports or recordings.

The internal viewer can store a local post-dive report in the optional `clip.dive` field.
Its `samples` carry simulation time `t` (seconds), NED `pos` (m), depth (m), heading (degrees),
speed (m/s), tension (N) and deployed length (m). Missing channels are omitted or null.
`events` are ordered `{kind, t, detail}` observations on the same clock. Report rows seek to the event time.
`metrics` contains the observed pile-approach peak speed, longest continuous snag overload in seconds,
correct recoveries and collision count. `cable` contains the last observed tether nodes in NED metres.
A completed S6 session may add `clip.trainee` with the local name, lesson and ISO start date.
Replays without these fields derive available evidence from their frames.

This draft does **not** yet implement lighting faults, course scheduling/aggregate grades,
SDK measurement fault adapters or permanent report storage. It is not ready for formal
training acceptance.

## Ocean current model

The host is authoritative for the water flow; the viewer only displays it. `current_here` (§3) is the
full local flow at the vehicle. The ambient flow combines the three-layer mean profile, turbulence and any configured wave.

* **Turbulence** (`qysim/flow.py`): large eddies (`TurbulenceField`) with an integral length of about half the
  water depth (2–15 m), advected with the depth-averaged current, so the integral time is ≈ 0.92 L/U; plus
  divergence-free eddies of 2.5–9 m with a −5/3 spectrum that hold 22 % of the streamwise variance (`EddyBand`).
  σu = `turbulence` × local mean speed at mid-depth, falling from the bed to the surface as exp(−height/depth);
  cross-stream and vertical σ are in the ratio 1 : 0.75 : 0.55. The field advances once per tick and does not
  depend on the step size. The intensities are provisional simulator assumptions; sources and measured
  comparisons are in `docs/reference/current-engine.md`.
* **Near-bed profile**: the bottom layer value applies at 0.1 × depth (1–3 m) above the bed; below it the
  speed follows the log law ln(h/z0)/ln(h_ref/z0) (it used to fall linearly over the last metre).
  `World.current_at` measures h from the local terrain (reef and seagrass relief), with z0 from the
  biome (assumed bed types, Soulsby 1990 values: harbour mud 0.02 cm, temperate/seagrass rippled sand
  0.6 cm, reef rock 3 cm; gravel 0.3 cm). Optional `CurrentProfile.z0` overrides it.
* Optional `CurrentProfile.pycnocline_m` puts a density interface at that depth: the surface layer's current
  applies above it and changes to the mid layer's within `pycnocline_thickness_m` (default 2 m). `current` then
  carries both fields. Absent (all shipped scenes) = the three layers blend linearly, as before.
* **Tide** (optional `current.tide`; absent = steady profile, today's behaviour). The layer speeds and
  directions are the flood flow at factor 1. Fields (all optional):
  `kind` `"rectilinear"`|`"rotary"`, `m2` (0–2, default 1) and `m2_phase_deg`, `s2` (0–1, default 0)
  and `s2_phase_deg`, `flood_dir` (rotate the profile so the surface floods toward it), `ebb_dir`
  (default reversed), `ebb_ratio` (0–2, default 1), `minor_ratio` (rotary, 0–1), `residual` (−1..1,
  non-tidal part of the factor), `time_scale` (default 1 = real time; >1 only for classroom
  demonstrations) and `start`: `"peak_flood"` (default), `"slack_before_ebb"`, `"peak_ebb"`,
  `"slack_before_flood"` or hours after peak flood. Factor = m2·cos(ωM2·τ+φ) + s2·cos(ωS2·τ+φ) +
  residual with the 12.42 h M2 period; a rectilinear factor below zero is ebb; a rotary tide adds
  `minor_ratio`·(sine terms) across the flood axis, turning clockwise, and never reaches slack.
  A pure M2 tide reproduces the NOAA Table 4A slack windows (≈ 23.8 min below 0.1 kn at a 1 kn
  maximum, ≈ 5.9 min at 4 kn).
* Optional `current.tide.period_s` replaces the principal constituent period (1 second to 7 days).
  S2 keeps its 12-hour period. Without an override the principal period remains 12.4206012 hours.
* Optional scenario `current.wave` describes one regular Airy wave, for example
  `{"height_m":0.45,"period_s":4,"direction_deg":75}`. Height is crest to trough, period is in seconds,
  and direction is propagation clockwise from north. Linear theory over the site's nominal depth h:
  ω² = gk tanh kh, horizontal amplitude (πH/T) cosh k(h−z)/sinh kh and vertical (πH/T) sinh k(h−z)/sinh kh
  with z positive down, so the vertical orbit stops at the bed and deep water (h > L/2) reduces to
  (πH/T) exp(−kz), k = (2π/T)²/g. With this field absent there is no orbital velocity.
* With the optional `"irregular":true` the same three fields describe a whole wind sea: significant height, peak
  period and main direction. `peakedness` (JONSWAP γ, default 2.1) and `seed` (the scenario seed) complete it.
  The host adds 24 Airy waves of equal energy between 0.6 and 3 times the peak frequency, with a cos²ˢ spread of
  directions (s = 10 at the peak), so there are wave groups and single waves up to about twice the significant
  height (`qysim/sea.py`). Clients that only read the three fields can draw one regular wave as before.
* The mean velocity at a fixed point is zero in both cases. What floats freely still drifts slowly along with the
  waves (Stokes drift), because it samples the orbital velocity on its own path; nothing is added for it.
* Optional scenario `current.bypass_flow` (default false) enables hull shoulder acceleration and
  porous net-pen shelter and bypass. The pen envelope (centre, radius, net bottom) comes from the scene's
  `pen_net` panels, one pen per scene. The grid and vehicle current carry these effects in the existing NED units.
* **Time-of-tide selector**: `{"type":"scenario",...,"tide_start":"slack_before_flood"}` (or hours,
  −13..13) starts a tidal scenario at that stage; host `current` messages also accept
  `"tide":{...}` (replace; `null` removes it) and `"tide_start"`. Invalid values are rejected with
  `invalid_command` and change nothing. Scenarios without a tide ignore `tide_start` on load.
* The former 18 % travelling sine "local flow" pattern (fixed 1 m/s drift toward 37.6°, independent of
  the real current) was removed; spatial variation now comes from the turbulence field.
* **Structures** (`StructureFlow`): slender members (piles, legs, braces, masts, ladders; any orientation,
  `qysim/flow_members.py`) have the measured mean wake of a circular cylinder (0.10 / 0.46 / 0.68 / 0.75 of the
  free stream 1.1 / 2 / 5 / 8 D behind the axis), a vortex street that is carried downstream (St = 0.2, period
  D / 0.2U: ≈ 30 s for a 6 m pile in 1 m/s, ≈ 6 s for a 1.2 m leg) and wake eddies; the speed beside them reaches
  about 1.5U. Members shelter each other. Hulls, wrecks, blocks and an uneven seabed
  (`qysim/flow_solver.py`) are solved once per scene and flow direction so that no water is created or lost and
  none crosses a surface: slower in front, faster beside, above and under the keel, a sheltered wake with eddies
  behind. A wall of kind `quay` turns the current along its face; other walls stop what reaches them. Flow is
  zero inside solids. Small snaggable seabed items (`type:"snag"`) add no wake; the bed roughness covers them.
  Not modelled: vortex shedding of hulls and wrecks, the horseshoe vortex and scour pit at the foot of piles.
* **Fluid acceleration**: the vehicle feels (displaced mass + added mass) × dv_c/dt and each tether
  node ρ·A·l·a + Ca·ρ·A·l·a_normal (Froude-Krylov plus the tether's normal added mass, Ca = 1 as MoorDyn),
  applied inside every tether solver substep. dv_c/dt is the finite-difference
  rate of the sampled flow along the path, low-passed (50 ms) and clipped at 3 m/s²; a neutral body
  therefore follows an oscillating flow with amplitude ratio ≈ 1, and steady flow is unchanged.
* **Hull sampling**: the engine samples the flow at the CG and six hull points (bow, stern, port,
  starboard, top, bottom); differences from the CG flow add a linearised drag force and torque, so
  wake edges and shear yaw or pitch the vehicle. Uniform flow gives exactly the old result.
  `current_here` stays the CG value.
* `World.current_at(point, t)` / `World.current_at_many(points, t)` return this **full local flow**
  (ambient + structures); the vehicle, tether nodes, silt, fish and work objects use it.
* `CurrentProfile.sample(position, seabed, t)` / `sample_many(...)` keep their signatures and return
  the **ambient** flow only (no structures, nominal seabed). `t` is accepted for compatibility; the field is evaluated at the
  profile clock that `step_gust(dt)` advances once per tick.
* **Viewer cues** (`state.flow_field`, optional): the host samples `World.current_at_many` on a
  5 × 5 × 2 grid around the selected vehicle (6 m spacing; the two levels 3 m above and below it,
  kept inside the water column) every 0.5 s of simulation time. `cm_s` holds integer cm/s,
  `[n, e, d]` per point, in index order `((i·ny + j)·nz + k)` with i along north, j east, k down.
  `seq` increases with every new grid; the same grid repeats in the states in between (about
  600 bytes, ≈ 5 % of a state). `tide` is `{factor, stage: flood|ebb|slack, minutes_to_slack}` when
  the scenario has a tide (`minutes_to_slack` is null for rotary tides). Viewers interpolate it
  trilinearly (clamped at the edges) and blend successive grids over 0.5 s
  (`viewer/flow_field.js`); drifting particles and kelp/seagrass sway use it, so they move with the
  same gusts, tide and wakes that push the vehicle. Clients that ignore it keep working; hosts
  that do not send it leave the viewer on its mean-profile fallback.
* **Fine flow grid** (`state.flow_near`, only for connections with the capability `flow_near`): same format and
  sampling period, 8 × 8 × 6 points 0.8 m apart around the lens of the selected vehicle, close enough for the
  eddies behind a pile. `drift [n, e]` (m/s) is the velocity at which the eddies travel: read the grid at
  `position − drift × (displayed host time − t)` to see the water of the moment. About 4 kB per grid, so use it
  together with `static_once`, which omits it between refreshes. The viewer puts it inside the coarse grid and
  carries the marine snow with the result (`viewer/fx/drift.js`). Mission recordings leave it out; without it the
  viewer matches the coarse grid to `current_here` at the vehicle.
* **Drawn sea**: where `current.wave` exists the viewer draws exactly those waves at the displayed host time
  (`viewer/fx/sea_waves.js`; surface up = Σ a cos(k(n·N + e·E) − ωt + φ)). An irregular sea therefore lists them as
  `components`, one row `[a m, ω rad/s, k rad/m, n, e, φ rad]` per wave. A scenario that only has presentation
  weather keeps its drawn sea state, which moves neither vehicle nor boat.

## Optional `state.tether_ops` (T21)

Older clients may ignore this object; absent means no cable operations feedback. It is an observer of the
tether solver (`qysim/tether_ops.py`) and applies no force.

* `turns` is the solver's net vehicle heading turns (`state.tether.turns`); `torque_nm` is the restoring yaw
  moment the solver applies for it (GJ × twist angle / deployed length, see the tether notes in §3).
  `twist_warning` is true beyond ±2 turns: a console / tender warning only, not an extra force.
* `events` is a rolling list of 20 `{id, code, metres?, mode?}` radio messages; codes are `length` (5 m bucket
  changes in either direction), `tension` (rated working load exceeded, same as `tether.warn`), `structure`
  (cable touching a structure), `twist`, `snag` (a recovery episode starts), `released`, `reel` (reel mode
  changed to `mode`: free|hold|pay_out|haul_in|auto) and `stall` (powered haul-in stalled).
* An episode starts when the solver reports a snag hook (`tether.snags`) or a wrap of at least a quarter turn
  (`tether.wraps`). `snag` is null or `{name, kind: snag|wrap, returned, tightening}`. Tightening accumulates
  vehicle-end load above the termination's rated working load (`tether.gland_working_load_n`).
* `result` is null or `{score, peak_n, elapsed, returned, correct, kind}` for the last episode. High scores
  need facing and returning to the cable point first, then unwinding in the reverse sense (wraps) or backing
  out until the hook lets go (snags); peak vehicle-end load relative to its working load and elapsed seconds
  reduce the score. Broken cables score zero.
* `slack_seconds` counts excess paid length over the direct span > 10 m; `taut_seconds` counts time with
  `tether.warn`. `discipline_score` (0–100) deducts one point per excess-slack second and two per warn second.

All thresholds and score weights are provisional training assumptions. Reel commands are unchanged (`payout`,
`auto_payout`, `reel`, controlling player only). Clump weights and a separately authorized multiplayer
tether-hand role are not yet supported.

## Optional procedure (T23)

`{ "type":"procedure", "action":"begin" }` opts this vehicle into the full deployment procedure.
Without it, existing SDK/RC behavior is unchanged. Subsequent actions are `check` (`key` in ordered
`seals, connector, trim, power, communication, camera, lights, thrusters, instruments, unlock`),
`test` (`index`, zero-based two-second diagnostic pulse), `skip`, `tender`, `lower`
(`point:"upstream"`), `water_confirm`, `recover`, `rinse`, `inspect`, `save` (`notes`).
Invalid progression returns the existing error envelope; accepted actions return `procedure_result`.
`state.procedure` (present only while this vehicle has opted in; absent otherwise) adds phase, checked keys, tests, dry time, penalty, events, elapsed time, peak depth,
peak cable length and notes. Physics enforces locked flight outside `diving`, including SDK input.
`state.score.procedure_penalty` is optional. Skips have a seeded 35% per-check fault probability
(training assumption); missing communication checks may cause control loss and forced cable recovery.
Recovery rate and wave modulation are provisional training approximations, not measured vessel limits.
`state.procedure.diagnostic_index` (optional) names the thruster being pulsed while `diagnostic > 0`.

### Optional deck flow (pre-dive check on the aft deck)

`{"type":"procedure","action":"begin","flow":"deck"}` selects the deck flow instead of the ten confirmations above
(without `flow` everything above is unchanged). Its hands-on checks run in the order
`walkaround, power, thrusters, lights, camera`:

* `look` (`station` 0–4: `front, port, top, rear, starboard`) records that the walk-around looked at a station;
  `check` `walkaround` needs all five. `report` (`station`, already looked at) reports a defect there: a hit sets
  `defect.found`, a miss adds 2 penalty points (`false_report` event). `fix` clears a found defect in 3 s
  (`defect.fixed`); the walk-around cannot be confirmed while a found defect is still on the vehicle.
* `check` `power` powers the vehicle (`powered`); `power` completes after a 3 s start-up (`boot` seconds left).
  `test` (`index`) is the same 2 s pulse as above; `thrusters` completes by itself after every thruster has been
  pulsed. The first `check` `lights` switches the lamps on (`lamps:true`); the second confirms them, switches them
  off and completes `lights`. `check` `camera` completes the checks and enters `launch`.
* The crew reports `trim` (4 s after begin), `instruments` and `communication` (2 s and 4 s after power) and
  `tender` (2 s after entering `launch`; sets `confirmed`) as `crew` events; nothing has to be sent for them.
  `tender` is still accepted. `skip` adds one penalty point per unfinished hands-on check and draws no random
  fault in this flow.
* Optional `begin` fields: `checks:"crew"` (easier presets: every check reported done, no defect, no penalty),
  `checks` as a non-empty list of check keys from the flow's order (directed story dives: only those are done by
  hand, in the usual order, and `order` lists just them; when the last one is done the crew reports the others,
  powers the vehicle and, with trim on, fits the matching plan; an unknown key is refused before anything moves),
  `defects:true` (career, campaign or exam context: with a seeded 50 % chance one defect is planted),
  `defect` (`line_fouled`, `guard_cracked`, `oring_debris`, `connector_unlocked` or `none`: force one, for
  scenario authors and tests) and `seed` (integer, mixed with the scenario key and seed; default 0). Without
  `defects` or `defect` nothing is ever planted; SDK sessions and quick launches never send `begin`.
* `state.procedure` adds `flow:"deck"`, `order`, `stations`, `seen`, `crew`, `powered`, `boot`, `lamps`, `fix` and
  `defect` (`null` or `{kind, station, thruster, found, fixed}`; `thruster` is the zero-based index for the two
  thruster defects).
* A defect not found before the walk-around is confirmed (or skipped) becomes a `fault` event
  (`check:"walkaround"`, `defect`, `fault`, `thruster`, 10 penalty points) during the dive, through models that
  already exist: `line_fouled` sets that thruster's `health` to 0.35 after it has run (> 10 % thrust) for 2 s in
  the water; `guard_cracked` sets it to 0 after 15 s of running; `oring_debris` raises the existing leak alarm
  (`leak.detected`) at 3 m; `connector_unlocked` degrades the link (severity 0.6: video lag, freeze episodes,
  lower telemetry rate) 8 s into the dive below 1 m. All timings and thresholds are training assumptions.

### Optional trim and ballast (Y1)

`begin` may include `trim:true`, and only together with `flow:"deck"`. The hands-on order becomes
`walkaround, trim, power, thrusters, lights, camera`. Without `trim`, that order, the crew `trim` report and
the buoyancy model are unchanged.

Optional `water_density` (kg/m³, 900–1100) and `equipment` (a list of `gripper`, `camera`, `lamp`) may be sent
on that `begin`, or authored on the scenario (`water_density`, `equipment`). Absent: density follows
`scenario.water` (`fresh` → 997, otherwise 1025) and no extra tool is fitted. The published camera and lamps
stay inside the baseline mass; `camera` and `lamp` here mean tools added on top of it.

`ballast` with `plan` `"keel"` or `"block"` fits one of the two kits. During `checks` it completes the `trim`
step. During `trim_adjust` it refits and stays on deck. The offer's matching plan is not sent to the client.
`keel` at 1025 kg/m³ with no extra tool leaves the load unset, so the rigid-body step is the same path as before.

After `water_check`, `trim_test` holds the vehicle level at about 2.5 m with thrust locked for 4 s, then appends
one `crew` event: `trim_ok`, `trim_sink`, `trim_rise`, `trim_list` or `trim_heavy`. `return_deck` (from
`water_check` or `trim_test`) goes to `trim_adjust` on the cradle. `lower` from `trim_adjust` puts the vehicle
back in the water. `water_confirm` is also accepted during `trim_test`. `checks:"crew"` with `trim:true` fits
the plan that matches the water and the tools, and still plants no defect.

`state.procedure.trim` is present only when `trim` was begun: `density`, `water` (`fresh`, `salt` or `custom`),
`gear` (`id`, `state`, optional `kg`), `choices` (`id`, `foam_l`, `lead_kg`), `selected`, `verdict`, `watching`.

`state.trim` is present only after a kit that is not the published residual was applied: `density`, `plan`,
`mass`, `net_buoyancy`, `cg`, `cb`, `level:"estimated"`. Masses, stations and the 4 s thresholds are
provisional, not measurements of a specific vehicle.

## Optional start point (assisted presentation)

`{"type":"start","point":"near_target"}` asks the host to move this vehicle to a spawn point a few metres short of
the scenario's first work point, at least 2.5 m above the bed, facing it. It is accepted only while the vehicle is
locked and has not opted into the deployment procedure; otherwise it returns the existing error envelope. The reply
is `{"type":"start_result","ok":bool,"start":{"pos":[n,e,d],"heading":deg}|null}` (`ok:false` when the scenario
offers no such point). Only the spawn point changes, as with the multiplayer spawn spread: the tether is re-laid
from the spool and the sensor estimates restart at the new pose; dynamics, RC and SDK semantics are unchanged.
The world object adds the optional `near_start` (same `pos`/`heading` shape) for scenarios that offer the point
(`qysim/start_point.py`); clients must tolerate its absence. Older hosts ignore the message. The viewer sends it
only from the `assisted` presentation (`nearStart` fidelity item, off in `real`), solo, before the first unlock.

## Optional forward imaging sonar (simulator extension)

Viewer sends `{"type":"operation","action":"sonar_subscribe","enabled":true,"range_m":30,
"noise":0.02,"multipath":0.05}`. Range: 2–50 m; noise and multipath: 0–1.
Defaults shown above. Disable with `enabled:false`; disconnect clears the subscription.
Only the subscribed connection receives `state.sonar`, refreshed at 5 Hz independently
of physics. Each frame contains Unix `timestamp`, `range_m`, `fov_deg:120`, `beams:256`,
`distance_m`, `intensity` (unsigned 8-bit integers), and `ghost_m` arrays.
Beam indices run from -60° (port) to +60° (starboard), relative to body forward.
Distances are slant ranges in metres; range limit means no return. First surfaces occlude
later targets. `ghost_m` is a weak synthetic multipath return (range limit means none).
Realistic scans quantise first-return range in 0.05 m bins. Optional paired arrays `sidelobe_m` and
`sidelobe_intensity` give the strongest neighbouring off-axis echo (same units as primary returns).
Ideal sensor mode uses the legacy scan with its original noise and multipath settings.
Noise, attenuation, target sizes and multipath are illustrative training assumptions,
not measurements of a specific instrument. This is a horizontal slice, without elevation resolution.
The SDK RPC `{"type":"sonar_latest"}` reads the latest subscribed primary vehicle frame,
or null before any scan. It does not enable scanning or change existing SDK calls.

## Optional simulator vision extension

Viewer message `{"type":"vision_results","detections":[{"cls":"coral","score":1,"box":[0.1,0.2,0.3,0.4]}]}`
reports normalized top-left xywh boxes. Reports are untrusted client assistance, never scoring authority.
RPC `{"type":"vision_results"}` reads the primary simulator vehicle's latest report with `age_s`;
after one second, returns `{"available":false,"detections":[]}`. Requires an active reporting viewer.
This is not a native SDK interface and is not aligned to the mock SDK's separately synthesized BGR frames.
Python extension: `QYCameraMediaStreamManage.get_sim_detections()`.

## State bandwidth and compatibility (H3, I2)

By default, state messages remain **complete snapshots**, including `flow_field`,
`power` and `thermal` on every tick. Optional means an older host may lack the
feature. Clients that have **not** negotiated a delta capability must not treat a
missing optional field as an implicit retained value.

`sdk_mock` uses request/response (`sdk/_client.py`) with no state-delta merge.
The ROS 2 bridge and other third-party consumers that omit caps keep receiving
full snapshots identical to pre-I2 hosts. H3 therefore kept full snapshots for
every connection; I2 adds an **opt-in** `static_once` capability (below). The
flow grid's existing `seq` and `t` still describe its 0.5 s sampling cadence.

### Optional capability: `static_once` (I2)

Clients may declare wire capabilities on `join`, `instructor_join`, or a
read-only `hello` (before or without joining):

```json
{"type":"join","room_id":"training","name":"Pilot","model_id":"x1","caps":["static_once"]}
{"type":"hello","caps":["static_once"]}
```

A second capability, `flow_near`, adds the fine flow grid ("Ocean current model") to this connection's states.
Unknown capability names are ignored. When the request carried `caps`, the
session / `instructor_session` reply echoes the accepted list as
`"caps":["static_once"]`; `hello_ack` always does. Omitting `caps` or sending `[]`
retains full snapshots for that connection, byte-compatible with older hosts. A
later `join` / `hello` replaces the connection's caps.

Only connections that accepted `static_once` may receive states with allowlisted
fields omitted when the value is unchanged since the last state sent on **that**
socket. Such a state carries `"delta":true`. A state **without** `delta` is always
a complete snapshot and replaces whatever the client retained. The host sends a
complete snapshot for the first state after join / hello / instructor_join, after
each `world` message (scenario, reset, model, membership), and whenever a field or
fleet seat sent earlier is no longer present (removal). Explicit `null` and value
changes are always forwarded on the tick they happen; there is no rate limit, so
power trips, leaks and thermal warnings are never delayed.

Allowlisted top-level fields (omit only when unchanged):

* Definitions / narrative: `vehicle`, `campaign`
* World-sticky mirrors: `appearance`, `paint_marks`, `room`, `mission`,
  `expedition`, `operation_mode`, `turbidity`
* Low-frequency systems: `power`, `thermal`, `flow_field`, `flow_near`, `link`, `leak`,
  `assist`, `health`, `nav`, `log`, `events`, `damage`, `photos`
* Sticky control metadata: `recording`, `remote_control`, `input_latched`,
  `control_generation`, `owner_id`, `vehicle_id`, `model_id`, `paused`,
  `battery`, `keep_depth`, `ctrl_mode`, `locked`, `depth_hold`

The same omission applies inside each `vehicles[]` entry for the overlapping
subset (`vehicle`, `power`, `thermal`, and the sticky / low-frequency keys listed
above that exist on fleet entries). High-rate pose, tether, sensors, score and
environment continue on every tick.

**Client responsibility:** a `static_once` client must merge each state into a
retained complete snapshot before use (`viewer/state_merge.js`): on a `delta`
state, take every key from the message and fill only the omitted allowlisted keys
(top level and per `vehicles[]` entry, matched by `vehicle_id`) from the retained
snapshot; keys outside the allowlist are never carried over. Merge every state on
the socket, including ones received before the `session` reply, and clear the
retained snapshot only when a new socket opens. A client must not skip a `delta`
state: one that drops snapshots to keep up (the viewer's link worker does) has to
fold the skipped delta into its successor (`coalesceStates`), otherwise changed
fields such as `locked`, `input_latched` or `control_generation` are lost. The live pilot
viewer and the instructor console declare the capability and merge. Replay does
**not** declare it: mission recordings store complete merged snapshots so older
replay tools keep working. `StateBuffer` receives already-merged frames.

Presentation snapshot floats use at most six significant decimal digits (relative
rounding error <= 5e-6), after existing field-specific rounding. This preserves
small nonzero values, unlike rounding everything to a fixed number of decimal
places. Exact clock/selector keys `t`, `timestamp`, `start`, `end`, `since`, `id`
and `seq` are excluded. Only the copied viewer snapshot is rounded; simulation
state, SDK method results and command processing are unchanged. Pose quaternion
components already have five decimal places and keep that precision. Frontend
interpolation, 0.5 s flow blending and input heartbeat timing are unchanged.

The server explicitly enables `compression="deflate"` (also the websockets
library default before H3). Compression is negotiated as RFC 7692
permessage-deflate; clients declining it still receive ordinary JSON text.
The standard server configuration uses a 12-bit window, memLevel 5 and context
takeover. A proxy or client's negotiation can change actual savings.

Run `python tools/state_size_report.py --output /tmp/state-size.json` from the
repository root. The adjacent CSV records every state payload; JSON includes
mean/max bytes, bytes/s per recipient and per room, and ten largest field paths.
Use `--source /path/to/baseline/simulator` for a baseline checkout and `--sonar`
for 5 Hz subscribed scans (held in intervening 30 Hz states, as on the server).
All catalogue scenarios plus seeded random are measured. Four recipients means
three supported pilot seats plus one instructor, not four pilot seats. The test
uses fixed seed 42, 3 s of 100 Hz physics and 30 Hz publication with forward input;
it is a reproducible short workload, not a worst-case bound. Sizes are UTF-8
payload bytes, excluding WebSocket/TCP/TLS headers, world messages, RC and video.
Field attribution includes keys but excludes enclosing punctuation; fleet entries
are grouped by `vehicles[].field`. Compressed sizes use one persistent raw-deflate
context per connection and remove the RFC 7692 sync-flush trailer, not standalone
zlib/gzip files. Actual throughput also depends on achieved server publication rate.

G7 adds optional `embedded: true` to `snag` obstacles whose geometry is already drawn by a scene GLB.
It suppresses only the duplicate procedural visual; collision and tether snag semantics are unchanged.
Absent means the existing standalone visual. Authored snag metadata uses the FieldMesh local frame;
`point`, `radius`, `height`, `hold_n` and `item` map to `SnagFeature`. `direction` describes the source
feature tangent; small sphere capsules sample angled features without changing the vertical capsule API.

### Aquaculture scene metadata (optional)

`world.scenario.aquaculture` only appears for `aquaculture_pen` and its site variants `aquaculture_pen_slack`
(slack-water current), `aquaculture_pen_inside` (vehicle and spool start inside the net, slack water; only the
`pen_recover` objective) and `aquaculture_pen_escape` (rising current, torn-net emergency): `center` (N/E metres),
`radius`, `net_depth`, `holes` (`id`, NED `pos`, metre `size`, `panel`, optional `truth` with `clock` /
`depth` for report UI), `dead_fish` (`id`, initial NED `pos`) and optional `basket` (`id`, NED `pos`,
`radius`). The escape variant also may include optional `escape` (`hole_id`, `priority`, `window_s`, `truth`).
Live fish and basket positions come from existing `state.operations.objects`; `kind: "dead_fish"` and
`kind: "collection_basket"` (with `graspable: false`) are optional. Existing arm ownership, load and release
semantics apply. Scenario objective kinds remain `pen_lap`, `pen_photo`, `pen_recover`; ordinary photo
commands capture hole evidence. Net visual motion is bounded to 0.05 m and never changes server collision
shapes. When `escape` is present the server may soften pen-school bounds toward the priority hole
(presentation only; not a stock / economics model).

### Chapter-1 site variants (optional catalogue keys)

Same clone pattern as the pen variants: each extends a Y5 launch and changes only scene data, so one physics turn
happens reliably (see `qysim/chapter1.py`). Catalogue keys: `harbor_inspection_turbid` (`harbor_growth` with a
strong near-bed turbid layer: about 1.5 m at the 12 m stations), `hull_inspection_berth` (`hull_quarter`, 5 m, a
northward flow that draws the vehicle towards the propeller), `sonar_search_echoes` (`sonar_search` plus two
decoy boulders: three echoes, one objective) and `harbor_inspection_signoff` (`harbor_signoff`, 5 m, pile A3
snaggable). Every one starts with a short tether and no pile wrapped. Base keys stay unchanged.

## L1 多語文字（相容性方案，尚未新增 wire 欄位）

本版只在 viewer 翻譯介面文字；語言不改變控制封包、識別碼、SDK、存檔或既有文字欄位。
舊伺服器與舊前端仍收到原本的繁體中文。不得用翻譯後的文字作為任務、機型或場景識別碼。

### 伺服器文字盤點

- `qysim/scenarios.py`：`STRINGS`、`INCIDENT_STRINGS`，場景名稱、簡報、目標與事故情境。
- `qysim/sensors.py`：`STRINGS`，感測器狀態的玩家說明。
- `qysim/debrief.py`：`STRINGS`，講評與事件說明。
- `qysim/aquaculture.py`：`STRINGS`，養殖作業的目標與提示。
- `qysim/fleet_names.py`：機型用途、標語與場景專名；型號不翻譯。
- `campaign/*.json`：章節 title、description／brief、對話 speaker／text、目標與結局等敘事內容。
- `viewer/menu_catalogue.json`、`viewer/scene_previews.json`：上述資料的匯出快照，不能只改快照；
  應在來源資料加入 key 後，由匯出工具保留 key。
- 任務／委託狀態中的 label、失敗 reason、獎勵名稱等亦需隨其來源盤點；不能假設所有字串都有 STRINGS。

### 採用方案：前端依穩定 key 翻譯

後續在保留所有現有文字欄位的前提下，新增選填 `i18n` 對照，例如對話節點：

```json
{"id":"welcome","text":"歡迎加入。","i18n":{"text":{"key":"campaign.prologue.welcome","params":{}}}}
```

`i18n` 的每個成員對應同物件的既有文字欄位；`key` 為穩定內容識別碼，`params` 為可選純資料物件。
新前端找到字典就插值，否則使用既有 `text`，最後才顯示缺值佔位符。舊前端忽略選填欄位即可。
參數一律當文字輸出或 escape，不接受伺服器提供的 HTML。禁止將字串翻譯寫回存檔或控制封包。
劇情建議使用 `campaign.<chapter>.<node>.<field>`，避免以中文內容當 key，修文不改 key。

不採取改寫全房間文字的方案：同一房間可有不同語言玩家。若未來需要伺服器本地化，
只能以選填、每連線的語言偏好協商，保留既有預設與 fallback，不可改共享狀態的語言。
本 PR 尚未實作此選填欄位，因此不需要伺服器升級或能力探測。

網箱側網障礙物的選填欄位 `torn_edge` 標出破洞邊緣，值為 `top` 或 `bottom`。省略時按完整網片繪製。
網箱外的野生魚群在 `world.habitat.fish_schools[]` 附上選填的 `wild: true`。
選填的 `species` 指定 kit 魚種識別碼（例如 `"aji"`）；前端有值才覆寫該場的預設魚種表。
網箱內的魚群沿用原有資料格式。

A host viewer can request directed presentation with optional `beats: true` on
`campaign_start`. Chapters with a beat script expose `campaign.directed`,
the current beat in `campaign.node` and wall plate positions in `campaign.plates`
(NED metres). The host sends `campaign_advance` with the current `beat` ID and
its declared `next` or timeout destination. Stale IDs are rejected. Node
checkpoint resumes, company courses and clients omitting the flag use existing nodes.

Directed state also includes `beat_since` (host simulation seconds), `missed`
(previous condition timed out), `drift` (absolute depth change in metres with
neutral sticks), `framedPhoto` (this beat has a usable shutter pose) and
`accepted` (accepted plates this run). Result entries for plate surveys add
optional `photos_accepted` and `photos_required` counts. The host rechecks
the condition or deadline before advancing and retains the count across reconnects.
A beat may carry an optional `shot` string naming a scripted camera shot that the viewer
plays while the beat lasts (the prologue's `ais` long shot). Viewers that do not know it ignore it.

季末 directed campaign 的節點可附 `onBreak`（主機確認斷纜後優先跳往的節點），
`outcome`（signed 或 aborted）與 `reward`（完成該節點才獲得）。
結算的 `campaign.results[].outcome` 為選填；aborted 仍完成敘事，保留實際照片數與斷纜狀態。

### 情境天候（選填）

`world.scenario.weather` 為選填物件，供各觀點及回放共用。四個成員均可省略。

| 欄位 | 值與作用 |
|---|---|
| `time_of_day` | `dawn`、`morning`、`day`、`dusk`、`night`。控制太陽仰角、天空及水下入射光。 |
| `cloud_cover` | 0 至 1 的雲覆蓋率。 |
| `sea_state` | 0 至 9 級海況，控制可見的湧浪與白沫。 |
| `rain` | 0 至 1 的相對降雨強度，0 為無雨。 |

缺省沿用場址天空、水下照明、原有水面與無雨設定。流場與纜力仍由主機的情境物理參數決定。

只有劇情情境在自己的資料裡帶天候（`qysim/weather.py` 列出來源）；訓練與自由潛水的情境不帶，畫面用預設的晴天上午。
`scenario` 指令可附選填的 `weather` 物件（成員同上，未知成員或超出範圍一律 `invalid_command`，且不載入情境），
自由潛水的地點卡用它送出玩家選的天氣：
`{"type":"scenario","key":"jacket_inspection","seed":42,"weather":{"time_of_day":"dusk","cloud_cover":0.3}}`。
之後的 `reset` 保留這個天氣；載入其他情境時改用該情境自己的設定。舊主機忽略這個欄位。
