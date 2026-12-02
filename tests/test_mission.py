"""Fake-clock mission acceptance tests; no actuator hardware is touched."""
import unittest

from firmware.shared.control import Motion, PERIOD
from firmware.shared.hardware import validate_config
from simulator.server import Simulation


def inputs(**changes):
    values = dict(distance_cm=100, tilt_deg=0, voltage=7.5,
                  current_a=.2, hazard='normal', ready=True)
    values.update(changes)
    return values


class MissionTests(unittest.TestCase):
    def start(self, now=0, **config):
        motion = Motion(**config)
        self.tick(motion, now)
        self.assertTrue(motion.command(now, 'arm', {}))
        self.assertTrue(motion.command(now, 'inspect', {}))
        self.tick(motion, now)
        return motion

    def tick(self, motion, now, **changes):
        motion.heartbeat(now)
        motion.update(now, inputs(**changes))

    def test_normal_trip_stops_then_reverses_and_disarms(self):
        m = self.start(allow_retreat=True)
        self.assertEqual((m.throttle, m.steering), (.2, 0))
        self.tick(m, 4999)
        self.assertEqual(m.phase, 'inspect')
        self.tick(m, 5000)
        self.assertEqual((m.phase, m.throttle), ('turnaround', 0))
        self.tick(m, 5499)
        self.assertEqual(m.throttle, 0)
        self.tick(m, 5500)
        self.assertEqual((m.phase, m.throttle), ('retreat', -.2))
        self.tick(m, 10499)
        self.assertEqual(m.throttle, -.2)
        self.tick(m, 10500)
        self.assertEqual((m.phase, m.throttle, m.steering), ('finished', 0, 0))
        self.assertFalse(m.armed)
        self.assertFalse(m.command(10500, 'inspect', {}))

    def test_early_hazard_returns_only_elapsed_entry_time(self):
        m = self.start(allow_retreat=True)
        self.tick(m, 700, hazard='danger')
        self.assertEqual((m.phase, m.throttle), ('ventilate', 0))
        self.tick(m, 5699, hazard='danger')
        self.assertEqual(m.throttle, 0)
        self.tick(m, 5700, hazard='danger')
        self.assertEqual(m.throttle, -.2)
        self.tick(m, 6400, hazard='danger')
        self.assertEqual((m.phase, m.throttle), ('finished', 0))

    def test_no_reverse_when_clear_path_is_disabled(self):
        for hazard, end in [('normal', 5500), ('warning', 10000)]:
            with self.subTest(hazard=hazard):
                m = self.start()
                self.tick(m, 5000, hazard=hazard)
                self.tick(m, end, hazard=hazard)
                self.assertEqual(m.throttle, 0)
                self.assertFalse(m.armed)
                self.assertEqual(m.phase, 'finished')

    def test_trip_clock_starts_with_first_forward_output(self):
        m = Motion(allow_retreat=True)
        self.tick(m, 0)
        m.command(0, 'arm', {})
        m.command(0, 'inspect', {})
        self.tick(m, 800)
        self.tick(m, 5799)
        self.assertEqual(m.phase, 'inspect')
        self.tick(m, 5800)
        self.assertEqual(m.phase, 'turnaround')

    def test_hazard_before_forward_output_never_reverses(self):
        m = Motion(allow_retreat=True)
        self.tick(m, 0)
        m.command(0, 'arm', {})
        m.command(0, 'inspect', {})
        self.tick(m, 100, hazard='danger')
        self.tick(m, 5100, hazard='danger')
        self.assertEqual((m.phase, m.throttle), ('finished', 0))
        self.assertFalse(m.armed)

    def test_hazard_during_turnaround_gets_full_ventilation(self):
        m = self.start(allow_retreat=True)
        self.tick(m, 5000)
        self.tick(m, 5200, hazard='warning')
        self.assertEqual(m.phase, 'ventilate')
        self.tick(m, 10199, hazard='danger')
        self.assertEqual(m.throttle, 0)
        self.tick(m, 10200, hazard='danger')
        self.assertEqual((m.phase, m.throttle), ('retreat', -.2))

    def test_active_trip_rejects_restart_and_manual_drive(self):
        for phase, at, hazard in [('inspect', 100, 'normal'),
                                  ('turnaround', 5000, 'normal'),
                                  ('ventilate', 100, 'warning'),
                                  ('retreat', 5500, 'normal')]:
            with self.subTest(phase=phase):
                m = self.start(allow_retreat=True)
                if phase == 'retreat':
                    self.tick(m, 5000)
                self.tick(m, at, hazard=hazard)
                timer = m.phase_at
                self.assertEqual(m.phase, phase)
                self.assertFalse(m.command(at, 'inspect', {}))
                self.assertFalse(m.command(at, 'drive', {'throttle': .5, 'steering': 1}))
                self.assertEqual((m.phase, m.phase_at), (phase, timer))

    def test_autonomy_clears_previous_manual_steering(self):
        m = Motion(allow_retreat=True)
        self.tick(m, 0)
        m.command(0, 'arm', {})
        m.command(0, 'drive', {'throttle': .3, 'steering': 1})
        self.tick(m, 1)
        self.assertTrue(m.command(1, 'inspect', {}))
        self.tick(m, 2, hazard='danger')
        self.assertEqual((m.throttle, m.steering), (0, 0))

    def test_faults_and_stop_disarm_every_active_phase(self):
        cases = [dict(ready=False), dict(distance_cm=None), dict(tilt_deg=35),
                 dict(voltage=6), dict(current_a=4), dict(hazard='fault')]
        for phase in ('inspect', 'turnaround', 'ventilate', 'retreat'):
            for fault in cases + ['peer_loss', 'stop']:
                with self.subTest(phase=phase, fault=fault):
                    m = self.start(allow_retreat=True)
                    at = 100
                    if phase in ('turnaround', 'retreat'):
                        self.tick(m, 5000)
                        at = 5100
                    if phase == 'retreat':
                        self.tick(m, 5500)
                        at = 5600
                    if phase == 'ventilate':
                        self.tick(m, 50, hazard='danger')
                    if fault == 'peer_loss':
                        m.update(at + 1000, inputs())
                    elif fault == 'stop':
                        m.command(at, 'stop', {})
                        self.tick(m, at)
                        self.assertTrue(m.latched)
                    else:
                        self.tick(m, at, **fault)
                    self.assertEqual((m.throttle, m.steering), (0, 0))
                    self.assertFalse(m.armed)

    def test_front_obstacle_stops_entry_but_is_not_a_rear_sensor(self):
        m = self.start(allow_retreat=True)
        self.tick(m, 100, distance_cm=10)
        self.assertFalse(m.armed)
        m = self.start(allow_retreat=True)
        self.tick(m, 5000)
        self.tick(m, 5500)
        self.tick(m, 5600, distance_cm=10)
        self.assertEqual(m.throttle, -.2)

    def test_configurable_durations_and_clock_rollover(self):
        start = PERIOD - 200
        m = self.start(start, allow_retreat=True, inspection_ms=300, turnaround_ms=100)
        self.tick(m, 100)
        self.assertEqual(m.phase, 'turnaround')
        self.tick(m, 200)
        self.assertEqual(m.throttle, -.2)
        self.tick(m, 500)
        self.assertEqual((m.phase, m.throttle), ('finished', 0))

    def test_invalid_mission_config_is_rejected(self):
        for key, values in {
            'inspection_ms': [0, -1, True, 1.5, float('nan'), '5000', 120001],
            'turnaround_ms': [0, 99, True, None, float('inf'), 10001],
            'allow_retreat': ['false', 1, None],
        }.items():
            for value in values:
                with self.subTest(key=key, value=value):
                    with self.assertRaises(ValueError):
                        Motion(**{key: value})

    def test_hardware_validation_rejects_timing_before_gpio_setup(self):
        pins = dict(zip(('uart_tx', 'uart_rx', 'sda', 'scl', 'motor_left_pwm',
                         'motor_left_a', 'motor_left_b', 'motor_right_pwm',
                         'motor_right_a', 'motor_right_b', 'servo', 'trig', 'echo'), range(1, 14)))
        with self.assertRaises(ValueError):
            validate_config(dict(role='motion', hardware_confirmed=True,
                                 pins=pins, inspection_ms=True))


class MissionIntegrationTests(unittest.TestCase):
    def test_reverse_status_comes_from_motion_board_not_gateway_config(self):
        for enabled in (True, False):
            with self.subTest(enabled=enabled):
                sim = Simulation(allow_retreat=enabled)
                sim.gateway.config['allow_clear_path_retreat'] = not enabled
                self.assertIsNone(sim.gateway.state()['retreat_enabled'])
                for now in range(0, 1500, 20):
                    sim.step(now)
                self.assertIs(sim.gateway.state()['retreat_enabled'], enabled)
                sim.gateway.peer.uart.enabled = False
                for now in range(1500, 2800, 20):
                    sim.step(now)
                self.assertIsNone(sim.gateway.state()['retreat_enabled'])

    def test_two_nodes_complete_normal_trip_with_configured_timings(self):
        sim = Simulation(allow_retreat=True, inspection_ms=600, turnaround_ms=200)
        self.trip(sim, None)

    def test_two_nodes_complete_early_hazard_trip_and_keep_fan_running(self):
        sim = Simulation(allow_retreat=True)
        finished_at = self.trip(sim, 'gas')
        for now in range(finished_at + 20, finished_at + 1200, 20):
            sim.step(now)
        self.assertEqual(sim.motion.phase, 'finished')
        self.assertEqual(sim.gateway.state()['motion']['phase'], 'finished')
        self.assertFalse(sim.gateway.state()['motion']['armed'])
        self.assertEqual(sim.motion_hardware.applied['throttle'], 0)
        headers = {'x-operator-token': 'demo-token',
                   'x-operator-session': 'trip-test', 'x-command-seq': '2'}
        self.assertIn('error', sim.gateway.command(now, headers, 'arm', {}))
        self.assertTrue(sim.hardware.applied['fan'])

    def trip(self, sim, hazard):
        for now in range(0, 1500, 20):
            sim.step(now)
        headers = {'x-operator-token': 'demo-token',
                   'x-operator-session': 'trip-test', 'x-command-seq': '0'}
        self.assertNotIn('error', sim.gateway.command(1500, headers, 'arm', {}))
        for now in range(1500, 1800, 20):
            sim.step(now)
        headers['x-command-seq'] = '1'
        self.assertNotIn('error', sim.gateway.command(1800, headers, 'inspect', {}))
        phases = set()
        for now in range(1800, 9000, 20):
            if hazard and now == 2200:
                sim.hardware.scenario = hazard
            sim.step(now)
            phases.add(sim.motion.phase)
            if sim.motion.phase == 'finished':
                break
        self.assertTrue({'inspect', 'retreat', 'finished'} <= phases)
        self.assertIn('ventilate' if hazard else 'turnaround', phases)
        self.assertEqual(sim.motion_hardware.applied['throttle'], 0)
        self.assertFalse(sim.motion.armed)
        return now
