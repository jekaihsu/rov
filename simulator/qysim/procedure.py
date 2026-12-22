"""Opt-in, per-vehicle deployment gates; generic training assumptions, not a vessel SOP.

Two check flows share the launch, dive and recovery phases:

* legacy (``begin`` without ``flow``): the ten ordered confirmations of T23, unchanged.
* deck (``begin`` with ``flow:"deck"``): only checks that are a real, observable action on the aft deck
  (walk-around, power on, thruster short test, lamp test, camera feed). Routine items (trim, compass and depth
  zero, communication, tender ready) are reported by the deck crew over the radio and need no click.
  In a career or training context the client may ask for a planted defect (``defects:true``); one realistic
  defect is then sometimes placed where the walk-around can reveal it. A defect that is missed becomes a fault
  after launch through models that already exist (thruster health, the leak alarm, link degradation).

Probabilities, timings and fault thresholds are training assumptions (docs/reference/real-rov-research.md,
BlueROV2 pre-dive list), not measured X1 values.
"""
import math
import random
from datetime import datetime, timezone

CHECKS = ('seals', 'connector', 'trim', 'power', 'communication', 'camera', 'lights',
          'thrusters', 'instruments', 'unlock')
# Deck flow: hands-on checks in order. Visual first (power off), then power and the in-air function tests.
DECK_CHECKS = ('walkaround', 'power', 'thrusters', 'lights', 'camera')
# Opt-in trim step (begin trim:true): one real ballast choice between the walk-around and power.
TRIM_ORDER = ('walkaround', 'trim', 'power', 'thrusters', 'lights', 'camera')
# Routine items the crew reports over the radio: (key, event that starts the timer, delay in seconds).
CREW_REPORTS = (('trim', 'begin', 4.), ('instruments', 'power', 2.), ('communication', 'power', 4.),
                ('tender', 'launch', 2.))
# Walk-around stations, in the order the camera walks round the vehicle on deck.
STATIONS = ('front', 'port', 'top', 'rear', 'starboard')
# Planted defects: where the walk-around can see them and the existing model a missed one drives after launch.
DEFECTS = {
    'line_fouled': {'station': 'side', 'fault': 'thruster_degraded'},
    'guard_cracked': {'station': 'side', 'fault': 'thruster_failed'},
    'oring_debris': {'station': 'top', 'fault': 'leak'},
    'connector_unlocked': {'station': 'rear', 'fault': 'link_degraded'},
}
PLANT_PROBABILITY = .5          # chance of one defect when the context allows it (training assumption)
DIAGNOSTIC_S = 2.               # one thruster short-test pulse
BOOT_S = 3.                     # power on until the vehicle answers (status LEDs, start-up tone); assumed
FIX_S = 3.                      # time to clear a found defect on deck
FALSE_REPORT_PENALTY = 2
FAULT_PENALTY = 10
# Missed-defect fault thresholds (training assumptions).
LINE_RUN_S = 2.                 # thruster running in the water before a loose line is drawn into the prop
LINE_HEALTH = .35               # line wound on the shaft: reduced thrust, same health model as collision damage
GUARD_RUN_S = 15.               # running time before a cracked guard piece breaks into the prop
LEAK_DEPTH_M = 3.               # debris on an O-ring seeps once the pressure differential builds
CONNECTOR_DIVE_S = 8.           # loose locking ring: the connector works under tether load and vibration
CONNECTOR_SEVERITY = .6         # above the comms model's freeze threshold: intermittent video and telemetry
RUNNING_FRACTION = .1           # thrust fraction counted as "running" for the line and guard faults


class Procedure:
    def __init__(self, sim):
        self.sim = sim
        self.started_at = datetime.now(timezone.utc).isoformat()
        self.active = False
        self.phase = 'quick'
        self.checked = []
        self.events = []
        self.failures = []
        self.dry_seconds = 0.
        self.penalty = 0
        self.max_depth = 0.
        self.max_cable = 0.
        self.elapsed = 0.
        self.recovered = 0.
        self.tests = set()
        self.notes = ''
        self.confirmed = False
        self.diagnostic = None
        self.diagnostic_left = 0.
        # Deck flow only (flow == 'deck'); the legacy flow leaves these untouched.
        self.flow = 'legacy'
        self.powered = False
        self.boot_left = 0.
        self.lamps = False
        self.seen = set()
        self.defect = None
        self.missed = None
        self.fix_left = 0.
        self.crew = []
        self.hands_on = None        # deck flow: optional subset of checks done by hand; the crew reports the rest
        self.crew_due = {}
        self.dive_time = 0.
        self.run_time = 0.
        # Trim step is off until begin asks for it. The offer is computed once; match stays server-side.
        self.trim_enabled = False
        self.trim_density = None
        self.trim_equipment = ()
        self.trim_offer = None
        self.trim_selected = None
        self.trim_verdict = None
        self.trim_watch = None
        self.trim_z0 = None

    @property
    def can_unlock(self):
        return not self.active or self.phase == 'diving'

    def _full_order(self):
        if self.flow == 'deck' and self.trim_enabled:
            return TRIM_ORDER
        if self.flow == 'deck':
            return DECK_CHECKS
        return CHECKS

    def _order(self):
        if self.flow == 'deck' and self.hands_on:
            return self.hands_on
        return self._full_order()

    @property
    def next_check(self):
        order = self._order()
        return order[len(self.checked)] if len(self.checked) < len(order) else None

    def action(self, msg):
        action = msg.get('action')
        sim = self.sim
        if action == 'begin':
            if msg.get('flow') not in (None, 'deck'):
                raise ValueError('未知的檢查流程')
            # A second begin after a control_generation bump is common while the deck panel is still
            # opening; treat an already-running checks phase as a no-op so the client can recover.
            if self.active:
                if self.phase != 'checks' or (msg.get('flow') == 'deck') != (self.flow == 'deck'):
                    raise ValueError('目前階段無法執行此操作')
                return {'type': 'procedure_result', 'procedure': self.state()}
            # Validated before anything moves, so a refused begin leaves the vehicle where it was.
            defect = self._plant(msg) if msg.get('flow') == 'deck' else None
            trim_ctx = self._trim_request(msg)
            hands_on = self._hands_on(msg.get('checks'), trim_ctx is not None) if msg.get('flow') == 'deck' else None
            self.active = True
            self.phase = 'checks'
            sim._spawn_framing_released = True
            self._place_on_deck()
            sim.vehicle.s.vel[:] = 0
            sim.rc_physical.rc_lock = sim.rc_sdk.rc_lock = 1
            # The sensors read the deck, not the water the scenario would have started in.
            sim.sensors.reset(sim)
            if msg.get('flow') == 'deck':
                self._begin_deck(msg, defect, trim_ctx, hands_on)
        elif self.trim_enabled and self._trim_action(action, msg):
            return {'type': 'procedure_result', 'procedure': self.state()}
        elif self.flow == 'deck' and self._deck_action(action, msg):
            return {'type': 'procedure_result', 'procedure': self.state()}
        elif action == 'check' and self.phase == 'checks':
            key = msg.get('key')
            if key != CHECKS[len(self.checked)]:
                raise ValueError('請依序完成檢查')
            if key == 'thrusters' and len(self.tests) != len(sim.health):
                raise ValueError('請逐顆短測推進器')
            self.checked.append(key)
            if len(self.checked) == len(CHECKS):
                self.phase = 'launch'
        elif action == 'test' and self.phase == 'checks' and self.checked == list(CHECKS[:7]):
            self._pulse(msg)
        elif action == 'skip' and self.phase == 'checks' and self.flow == 'deck':
            # Skipping creates no fault by itself; a planted defect that was not found stays on the vehicle.
            self.penalty += len(self._order()) - len(self.checked)
            self.diagnostic_left = self.boot_left = self.fix_left = 0.
            self.lamps = False
            self._enter_launch()
        elif action == 'skip' and self.phase == 'checks':
            for key in CHECKS:
                if key not in self.checked and sim.rng.random() < .35:
                    self.failures.append(key)
            self.penalty += len(CHECKS) - len(self.checked)
            self.phase = 'launch'
        elif action == 'tender' and self.phase == 'launch':
            self.confirmed = True
        elif action == 'lower' and self.phase == 'launch':
            if msg.get('point') != 'upstream' or not self.confirmed:
                raise ValueError('請選上游下水點並與纜線手確認；禁止拋擲')
            self._lower_in()
        elif action == 'water_confirm' and self.phase in ('water_check', 'trim_test'):
            self.phase = 'diving'
        elif action == 'recover' and self.phase == 'diving':
            if sim.depth > .8 or sim.rc.rc_lock != 1:
                raise ValueError('請先回到水面並上鎖')
            sim._stop_record()
            self.phase = 'recovering'
        elif action == 'rinse' and self.phase == 'post':
            self.phase = 'inspect'
        elif action == 'inspect' and self.phase == 'inspect':
            self.phase = 'log'
        elif action == 'save' and self.phase == 'log':
            self.notes = str(msg.get('notes', ''))[:4000]
            self.phase = 'complete'
        else:
            raise ValueError('目前階段無法執行此操作')
        self.events.append({'t': round(sim.t, 2), 'action': action, 'phase': self.phase})
        return {'type': 'procedure_result', 'procedure': self.state()}

    def _pulse(self, msg):
        index = msg.get('index')
        if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < len(self.sim.health):
            raise ValueError('無效推進器')
        # Diagnostic pulse is accounted separately from the locked flight controller.
        if self.diagnostic_left > 0:
            raise ValueError('短測進行中')
        self.diagnostic = index
        self.diagnostic_left = DIAGNOSTIC_S

    # ── deck flow ────────────────────────────────────────────────────────────
    def _begin_deck(self, msg, defect, trim_ctx=None, hands_on=None):
        self.flow = 'deck'
        self.hands_on = None
        if trim_ctx is not None:
            self._arm_trim(trim_ctx)
        self._schedule('begin')
        if msg.get('checks') == 'crew':
            # Easier presets: the crew has done the checks; no defect is planted and nothing is penalised.
            # With trim on, they also fitted the plan that matches today's water and tools.
            self.checked = list(self._order())
            self.powered = True
            if self.trim_enabled:
                self._apply_plan(self.trim_offer['match'])
            self._enter_launch()
            self._report('tender')
            return
        self.hands_on = hands_on
        self.defect = defect

    @staticmethod
    def _hands_on(keys, trim):
        """Optional ``checks`` list: the deck checks the pilot does by hand, kept in the usual order."""
        if not isinstance(keys, list):
            return None
        order = TRIM_ORDER if trim else DECK_CHECKS
        if not keys or any(not isinstance(key, str) or key not in order for key in keys):
            raise ValueError('checks 清單只能含本流程的檢查項目')
        return tuple(key for key in order if key in keys)

    def _crew_finishes(self):
        """After the hands-on subset the crew does the remaining checks and reports them over the radio."""
        for key in self._full_order():
            if key in self.checked:
                continue
            if key == 'power' and not self.powered:
                self.powered = True
                self._schedule('power')
            if key == 'trim' and self.trim_enabled:
                self._apply_plan(self.trim_offer['match'])
            self._report(key)

    def _trim_request(self, msg):
        """None when trim is off. A bad optional field is refused before the vehicle moves."""
        if msg.get('trim') is None or msg.get('trim') is False:
            return None
        if msg.get('trim') is not True:
            raise ValueError('trim 必須是布林值')
        if msg.get('flow') != 'deck':
            raise ValueError('配平步驟只在甲板流程')
        from .trim import parse_request
        return parse_request(self.sim.scenario, msg)

    def _arm_trim(self, ctx):
        from .trim import build_offer
        density, equipment = ctx
        self.trim_enabled = True
        self.trim_density = density
        self.trim_equipment = equipment
        self.trim_offer = build_offer(self.sim.vehicle, density, equipment)

    def _apply_plan(self, plan):
        from .trim import PLANS, realize
        if plan not in PLANS:
            raise ValueError('未知的配重')
        self.trim_selected = plan
        self.trim_verdict = None
        self.trim_watch = None
        self.sim.vehicle.trim_load = realize(
            self.sim.vehicle, self.trim_density, self.trim_equipment, plan, self.trim_offer)

    def _trim_public(self):
        offer = self.trim_offer
        return {
            'density': round(self.trim_density, 1),
            'water': offer['water'],
            'gear': offer['gear'],
            'choices': offer['choices'],
            'selected': self.trim_selected,
            'verdict': self.trim_verdict,
            'watching': self.phase == 'trim_test' and self.trim_verdict is None,
        }

    def _trim_action(self, action, msg):
        """Ballast choice, the hands-off watch, and a return to the deck. False if not our phase."""
        if action == 'ballast' and self.phase == 'checks' and self.next_check == 'trim':
            self._apply_plan(msg.get('plan'))
            self._complete('trim')
        elif action == 'ballast' and self.phase == 'trim_adjust':
            self._apply_plan(msg.get('plan'))
        elif action == 'trim_test' and self.phase == 'water_check':
            self._begin_trim_test()
        elif action == 'return_deck' and self.phase in ('trim_test', 'water_check'):
            self._return_deck()
        elif action == 'lower' and self.phase == 'trim_adjust':
            if not self.trim_selected:
                raise ValueError('先選定配重')
            self._lower_in()
        else:
            return False
        self.events.append({'t': round(self.sim.t, 2), 'action': action, 'phase': self.phase})
        return True

    @property
    def in_sling(self):
        """The crew keeps the vehicle clear of the transom until the water check is accepted."""
        return self.active and self.phase == 'water_check' and self.sim.vessel is not None

    def _hold_lowered(self):
        from .physics import cross3, q_conj, q_rot
        ship = self.sim.vessel
        state = self.sim.vehicle.s
        state.pos[:] = ship.spool + q_rot(ship.q, (-1., self.berth, .5))
        velocity = ship.velocity + cross3(ship.omega, state.pos - ship.pos)
        state.vel[:] = q_rot(q_conj(state.q), velocity)
        state.omega[:] = 0

    def _lower_in(self):
        """Lower clear of the transom, or upstream of a fixed spool. Also used after a re-trim."""
        from .physics import q_rot
        sim = self.sim
        self.phase = 'water_check'
        self.trim_verdict = None
        state = sim.vehicle.s
        if sim.vessel is not None:
            self._hold_lowered()
        else:
            state.pos[:] = self.outlet
            state.pos[2] = .5
            flow = sim.world.current.sample(state.pos, sim.world.seabed_depth, sim.t)
            horizontal = math.hypot(float(flow[0]), float(flow[1]))
            if horizontal > .01:
                state.pos[:2] -= flow[:2] / horizontal
            state.vel[:] = 0
            state.omega[:] = 0
        from .tether import Tether
        gland = sim.vehicle.s.pos + q_rot(sim.vehicle.s.q, sim.tether.gland_body)
        sim.tether = Tether(sim.world, self.outlet, gland, sim.tether.length, sim.tether.p,
                            gland_body=sim.tether.gland_body, hull=sim.tether.hull)
        sim.tether.settle(2., sim.vehicle.s.pos, sim.vehicle.s.q)
        sim.sensors.reset(sim)

    def _begin_trim_test(self):
        """Push the vehicle down and let go: the real half-depth release, at a training depth."""
        from .physics import q_from_euler, q_rot, q_to_euler
        from .tether import Tether
        from .trim import TEST_DEPTH_M
        sim = self.sim
        self.phase = 'trim_test'
        self.trim_verdict = None
        self.trim_watch = 0.
        yaw = q_to_euler(sim.vehicle.s.q)[2]
        sim.vehicle.s.q = q_from_euler(0., 0., yaw)
        sim.vehicle.s.omega[:] = 0
        sim.vehicle.s.vel[:] = 0
        sim.vehicle.s.pos[2] = TEST_DEPTH_M
        gland = sim.vehicle.s.pos + q_rot(sim.vehicle.s.q, sim.tether.gland_body)
        sim.tether = Tether(sim.world, self.outlet, gland, sim.tether.length, sim.tether.p,
                            gland_body=sim.tether.gland_body, hull=sim.tether.hull)
        sim.tether.settle(1., sim.vehicle.s.pos, sim.vehicle.s.q)
        sim.vehicle.s.vel[:] = 0
        sim.vehicle.s.omega[:] = 0
        self.trim_z0 = float(sim.vehicle.s.pos[2])

    def _return_deck(self):
        from .physics import q_from_euler, q_to_euler
        sim = self.sim
        self.phase = 'trim_adjust'
        self.trim_verdict = None
        self.trim_watch = None
        yaw = q_to_euler(sim.vehicle.s.q)[2]
        sim.vehicle.s.q = q_from_euler(0., 0., yaw)
        sim.vehicle.s.vel[:] = 0
        sim.vehicle.s.omega[:] = 0
        self._place_on_deck()

    def _judge_trim(self):
        from .physics import q_to_euler
        from .trim import classify
        sim = self.sim
        roll, pitch, _ = q_to_euler(sim.vehicle.s.q)
        verdict = classify(float(sim.vehicle.s.pos[2]) - self.trim_z0, math.degrees(roll), math.degrees(pitch))
        self.trim_verdict = verdict
        self.events.append({'t': round(sim.t, 2), 'action': 'crew', 'key': f'trim_{verdict}', 'phase': self.phase})

    def _plant(self, msg):
        """One seeded defect, only when the client's context allows it (career, campaign, exam) or forces one."""
        forced = msg.get('defect')
        seed = msg.get('seed', 0)
        if isinstance(seed, bool) or not isinstance(seed, int):
            raise ValueError('seed must be an integer')
        if forced is not None and forced != 'none' and forced not in DEFECTS:
            raise ValueError('未知的瑕疵種類')
        if forced == 'none' or (forced is None and msg.get('defects') is not True):
            return None
        scenario = self.sim.scenario
        rng = random.Random(f'predive:{scenario.key}:{scenario.seed}:{seed}')
        if forced is None:
            if rng.random() >= PLANT_PROBABILITY:
                return None
            forced = rng.choice(sorted(DEFECTS))
        defect = {'kind': forced, 'thruster': None, 'found': False, 'fixed': False}
        station = DEFECTS[forced]['station']
        if station == 'side':
            thrusters = self.sim.vehicle.thrusters
            sides = [i for i, (_, pos, _) in enumerate(thrusters) if abs(pos[1]) > .01]
            index = rng.choice(sides or list(range(len(self.sim.health))))
            defect['thruster'] = index
            station = 'port' if thrusters[index][1][1] < 0 else 'starboard'
        defect['station'] = STATIONS.index(station)
        return defect

    def _schedule(self, trigger):
        for key, start, delay in CREW_REPORTS:
            if self.trim_enabled and key == 'trim':
                continue
            if start == trigger and key not in self.crew and key not in self.crew_due:
                self.crew_due[key] = self.elapsed + delay

    def _report(self, key):
        self.crew_due.pop(key, None)
        if key in self.crew:
            return
        self.crew.append(key)
        if key == 'tender':
            self.confirmed = True
        self.events.append({'t': round(self.sim.t, 2), 'action': 'crew', 'key': key, 'phase': self.phase})

    def _enter_launch(self):
        """All deck checks done or skipped: a defect not cleared by now is missed and armed as a dive fault."""
        for key, _, _ in CREW_REPORTS:
            if key == 'tender' or (self.trim_enabled and key == 'trim'):
                continue
            self._report(key)
        if self.defect and not self.defect['fixed']:
            self.missed = self.defect['kind']
        self.phase = 'launch'
        self._schedule('launch')

    def _complete(self, key):
        self.checked.append(key)
        self.events.append({'t': round(self.sim.t, 2), 'action': 'checked', 'key': key, 'phase': self.phase})
        if key == 'power':
            self._schedule('power')
        if len(self.checked) == len(self._order()):
            if self.hands_on:
                self._crew_finishes()
            self._enter_launch()

    @staticmethod
    def _station(msg):
        station = msg.get('station')
        if isinstance(station, bool) or not isinstance(station, int) or not 0 <= station < len(STATIONS):
            raise ValueError('無效檢查位置')
        return station

    def _deck_action(self, action, msg):
        """Deck-flow actions during the checks. Returns False for actions the shared code handles."""
        if self.phase != 'checks' or action not in ('look', 'report', 'fix', 'check', 'test'):
            return False
        expected = self.next_check
        if action == 'look' and expected == 'walkaround':
            self.seen.add(self._station(msg))
        elif action == 'report' and expected == 'walkaround':
            self._report_defect(self._station(msg))
        elif action == 'fix' and expected == 'walkaround':
            defect = self.defect
            if not defect or not defect['found'] or defect['fixed'] or self.fix_left > 0:
                raise ValueError('沒有待排除的異常')
            self.fix_left = FIX_S
        elif action == 'test' and expected == 'thrusters':
            self._pulse(msg)
        elif action == 'check' and msg.get('key') == expected:
            self._deck_check(expected)
        else:
            raise ValueError('請依序完成檢查')
        self.events.append({'t': round(self.sim.t, 2), 'action': action, 'phase': self.phase})
        return True

    def _report_defect(self, station):
        if station not in self.seen:
            raise ValueError('請先走到該位置查看')
        defect = self.defect
        t = round(self.sim.t, 2)
        if defect and defect['station'] == station:
            if not defect['found']:
                defect['found'] = True
                self.events.append({'t': t, 'action': 'defect_found', 'defect': defect['kind']})
            return
        self.penalty += FALSE_REPORT_PENALTY
        self.events.append({'t': t, 'action': 'false_report', 'station': station})

    def _deck_check(self, key):
        if key == 'walkaround':
            if len(self.seen) < len(STATIONS):
                raise ValueError('請繞機看完每個位置')
            if self.fix_left > 0 or (self.defect and self.defect['found'] and not self.defect['fixed']):
                raise ValueError('先排除發現的異常')
            if self.defect and not self.defect['found']:
                self.missed = self.defect['kind']    # walked past it: it goes into the water
            self._complete(key)
        elif key == 'power':
            if self.powered:
                raise ValueError('開機中')
            self.powered = True
            self.boot_left = BOOT_S
        elif key == 'lights':
            # First press lights both lamps on deck; the second confirms them and switches them off again
            # (lamps are not left burning in air).
            if not self.lamps:
                self.lamps = True
                return
            self.lamps = False
            self._complete(key)
        elif key == 'camera':
            self._complete(key)
        else:
            raise ValueError('逐顆短測後自動完成')

    def _deck_step(self, dt):
        if self.phase == 'checks':
            for key, due in list(self.crew_due.items()):
                if key != 'tender' and self.elapsed >= due:
                    self._report(key)
            if self.fix_left > 0:
                self.fix_left = max(0., self.fix_left - dt)
                if self.fix_left == 0:
                    self.defect['fixed'] = True
                    self.events.append({'t': round(self.sim.t, 2), 'action': 'defect_fixed',
                                        'defect': self.defect['kind']})
            if self.boot_left > 0:
                self.boot_left = max(0., self.boot_left - dt)
                if self.boot_left == 0:
                    self._complete('power')
            if (self.next_check == 'thrusters' and self.diagnostic_left == 0
                    and len(self.tests) == len(self.sim.health)):
                self._complete('thrusters')
        elif self.phase == 'launch' and self.elapsed >= self.crew_due.get('tender', math.inf):
            self._report('tender')
        elif self.phase == 'trim_test' and self.trim_verdict is None:
            self.trim_watch += dt
            from .trim import WATCH_S
            if self.trim_watch >= WATCH_S:
                self._judge_trim()
        elif self.phase == 'diving' and self.missed:
            self._missed_fault(dt)

    def _missed_fault(self, dt):
        """A missed defect shows up after launch through the models the simulator already has."""
        sim = self.sim
        self.dive_time += dt
        kind = self.missed
        index = self.defect['thruster']
        if index is not None:                    # in the water: the dive phase starts afloat
            limit = RUNNING_FRACTION * sim.vehicle.p.thruster_max
            if abs(float(sim.vehicle.s.thrust[index])) > limit:
                self.run_time += dt
        if kind == 'line_fouled' and self.run_time >= LINE_RUN_S:
            sim.health[index] = min(float(sim.health[index]), LINE_HEALTH)
            sim._log('damage', f'T{index + 1} 推進器被纜繩纏住，推力剩 {sim.health[index] * 100:.0f}%')
        elif kind == 'guard_cracked' and self.run_time >= GUARD_RUN_S:
            sim.health[index] = 0.
            sim._log('damage', f'T{index + 1} 護罩碎片卡入螺旋槳，推進器失效')
        elif kind == 'oring_debris' and sim.depth >= LEAK_DEPTH_M:
            sim.leak = True
            sim._log('leak', '艙體漏水警報：O 形環密封面有異物')
        elif kind == 'connector_unlocked' and sim.depth > 1 and self.dive_time >= CONNECTOR_DIVE_S:
            sim.link.degrade(CONNECTOR_SEVERITY)
            sim._log('link', '纜線接頭固定環未鎖緊，通訊時斷時續')
        else:
            return
        self.missed = None
        self.penalty += FAULT_PENALTY
        self.events.append({'t': round(sim.t, 2), 'action': 'fault', 'check': 'walkaround', 'defect': kind,
                            'fault': DEFECTS[kind]['fault'], 'thruster': index})

    def _dry_warning(self):
        if self.dry_seconds > 30 and not any(e.get('action') == 'dry_warning' for e in self.events):
            self.penalty += 10
            self.events.append({'t': self.sim.t, 'action': 'dry_warning'})

    def step(self, dt):
        if not self.active:
            return
        sim = self.sim
        if not self.can_unlock:
            sim.rc_physical.rc_lock = sim.rc_sdk.rc_lock = 1
        self.elapsed += dt
        self.max_depth = max(self.max_depth, sim.depth)
        self.max_cable = max(self.max_cable, sim.tether.length)
        if self.diagnostic_left > 0:
            duration = min(dt, self.diagnostic_left)
            self.dry_seconds += duration
            self.diagnostic_left = max(0., self.diagnostic_left - dt)
            if self.diagnostic_left == 0:
                self.tests.add(self.diagnostic)
            self._dry_warning()
        if self.flow == 'deck':
            self._deck_step(dt)
        if self.phase in ('checks', 'launch', 'trim_adjust', 'post', 'inspect', 'log', 'complete'):
            self._place_on_deck()
            sim.vehicle.s.vel[:] = 0
        if self.phase == 'diving' and sim.depth > 1 and self.failures:
            key = self.failures.pop(0)
            if key not in ('thrusters', 'lights'):
                self.phase = 'recovering'
                sim.rc_physical.rc_lock = sim.rc_sdk.rc_lock = 1
            elif key == 'thrusters':
                sim.health[0] = .5
            else:
                sim.rc_physical.right_switch = sim.rc_sdk.right_switch = 0
            self.penalty += 10
            self.events.append({'t': sim.t, 'action': 'fault', 'check': key})
        if self.phase == 'recovering':
            sim.vehicle.current_ned = sim.world.current.sample(
                sim.vehicle.s.pos, sim.world.seabed_depth, sim.t)
            # A training recovery rate, reduced by current and wave phase; not a measured limit.
            speed = float(sum(x * x for x in sim.vehicle.current_ned)) ** .5
            rate = .4 / (1 + speed + .3 * abs(math.sin(sim.t)))
            target = self.outlet
            if sim.vessel is not None:
                # A stopped pilot is hauled to a clear pickup position, short of the transom.
                from .physics import q_rot
                target = target + q_rot(sim.vessel.q, (-.75, self.berth, 0.))
            dx = float(target[0] - sim.vehicle.s.pos[0])
            dy = float(target[1] - sim.vehicle.s.pos[1])
            distance = math.hypot(dx, dy)
            if distance > .01:
                fraction = min(1., rate * dt / distance)
                sim.vehicle.s.pos[0] += dx * fraction
                sim.vehicle.s.pos[1] += dy * fraction
                distance *= 1. - fraction
            sim.vehicle.s.pos[2] = max(0., sim.depth - rate * dt)
            if sim.depth <= .05 and distance < .75:
                self.recovered += rate * dt
            if self.recovered >= .5:
                self.phase = 'post'

    def state(self):
        state = dict(started_at=self.started_at, active=self.active, phase=self.phase,
                     checked=self.checked, tests=sorted(self.tests),
                     dry_seconds=self.dry_seconds, penalty=self.penalty, events=self.events[-200:],
                     elapsed=round(self.elapsed, 1), max_depth=round(self.max_depth, 2),
                     max_cable=round(self.max_cable, 1), notes=self.notes, confirmed=self.confirmed,
                     thrusters=len(self.sim.health), diagnostic=self.diagnostic_left)
        if self.diagnostic_left > 0:
            state['diagnostic_index'] = self.diagnostic
        if self.flow == 'deck':
            state.update(flow='deck', order=list(self._order()), stations=list(STATIONS), seen=sorted(self.seen),
                         crew=list(self.crew), powered=self.powered, boot=round(self.boot_left, 2),
                         lamps=self.lamps, fix=round(self.fix_left, 2),
                         defect=dict(self.defect) if self.defect else None)
            if self.trim_enabled:
                state['trim'] = self._trim_public()
        return state

    def score(self, base):
        if not self.active:
            return base
        result = dict(base)
        result['score'] = max(0, result.get('score', 0) - self.penalty)
        result['penalty_total'] = result.get('penalty_total', 0) + self.penalty
        result['procedure_penalty'] = self.penalty
        return result

    @property
    def outlet(self):
        return self.sim.vessel.spool if self.sim.vessel is not None else self.sim.scenario.spool_pos

    @property
    def berth(self):
        """Separate the three lifting positions across the stern. Positive is starboard."""
        return {"v2": 1.3, "v3": -1.3}.get(self.sim.vehicle_id, 0.)

    def _place_on_deck(self):
        from .physics import q_rot
        sim = self.sim
        if sim.vessel is not None:
            sim.vehicle.s.pos[:] = self.outlet + q_rot(sim.vessel.q, (2., self.berth, -.5))
        else:
            sim.vehicle.s.pos[:] = self.outlet
            sim.vehicle.s.pos[0] += 2.
            sim.vehicle.s.pos[2] = -.5

    @property
    def supported(self):
        phases = ('checks', 'launch', 'trim_adjust', 'recovering', 'post', 'inspect', 'log', 'complete')
        return self.active and self.phase in phases or self.in_sling

    def deck_step(self, dt):
        """Deck or recovery line supports the hull; recovery uses a prescribed hauling rate."""
        if not self.supported:
            return False
        sim = self.sim
        sim.vehicle.s.thrust[:] = 0
        sim.vehicle.shaft[:] = 0
        if self.in_sling:
            self._hold_lowered()
        else:
            sim.vehicle.s.vel[:] = 0
        if self.diagnostic_left > 0:
            sim.vehicle.s.thrust[self.diagnostic] = .05 * sim.vehicle.p.thruster_max
            sim.vehicle.shaft[self.diagnostic] = math.sqrt(.05)
        sim.t += dt
        return True
