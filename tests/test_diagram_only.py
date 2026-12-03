import unittest
from hardware_fakes import config, Clock, FakeMachine
from firmware.shared.actuators import MotorBank
from firmware.shared.hardware import Hardware, validate_config
from firmware.shared.control import Motion
from firmware.shared.runtime import MotionNode, Peer
from firmware.bringup.motor_test import MotorTest
from simulator.server import Wire, Simulation


def diagram_config():
    c = config()
    c.update(motor_driver='TB6612FNG', motor_layout='single_channel_parallel',
             motor_standby_mode='hardwired_high', motion_mode='timed_demo',
             timed_demo_confirmed=True, inspection_ms=5000)
    c['pins'] = dict(uart_tx=1, uart_rx=2, motor_pwm=5, motor_a=9, motor_b=10, servo=18)
    return c


class DiagramOnlyTests(unittest.TestCase):
    def test_single_channel_no_gpio_standby_no_b_channel_and_safe_reversal(self):
        c = diagram_config(); machine = FakeMachine(); motors = MotorBank(c, machine)
        self.assertEqual(set(machine.pwms), {5})
        self.assertEqual(set(machine.pins), {5,9,10})
        motors.request(.2, 0); self.assertEqual(machine.pins[9].level, 1)
        motors.request(-.2, 1); self.assertEqual(machine.pwms[5].duty, 0)
        motors.request(-.2, 101); self.assertEqual(machine.pins[10].level, 1)
        motors.stop(102); self.assertEqual(machine.pwms[5].duty, 0)
        self.assertEqual((machine.pins[9].level,machine.pins[10].level), (0,0))

    def test_parallel_group_settings_fault_cleanup_and_invalid_independent_command(self):
        c = diagram_config(); c.update(motor_inverted=True,motor_pwm_limit=.15)
        machine=FakeMachine(); motors=MotorBank(c,machine)
        motors.request(.2,0)
        self.assertEqual(machine.pwms[5].duty,int(.15*65535))
        self.assertEqual(machine.pins[10].level,1)
        with self.assertRaises(ValueError): motors.request(.2,1,'left')
        self.assertEqual(machine.pwms[5].duty,0)
        motors.request(.2,200); machine.pwms[5].broken_duty=True; motors.stop(201)
        self.assertTrue(motors.faulted); self.assertTrue(machine.pwms[5].detached)
        self.assertEqual((machine.pins[9].level,machine.pins[10].level),(0,0))

    def test_invalid_or_mixed_layout_fails_before_gpio_and_bench_is_shared(self):
        for changes in (dict(motor_standby=14),dict(motor_right_pwm=6),dict(motor_a=25)):
            c=diagram_config();c['pins'].update(changes);machine=FakeMachine()
            with self.subTest(changes=changes), self.assertRaises(ValueError): MotorBank(c,machine)
            self.assertEqual(machine.events,[])
        c=diagram_config(); c['pins']={k:v for k,v in c['pins'].items() if k.startswith('motor_')}
        machine=FakeMachine();test=MotorTest(c,machine,Clock())
        test.pulse('both',.15,100); self.assertEqual(machine.pwms[5].duty,0)
        with self.assertRaises(ValueError): test.pulse('left',.15,100)

    def test_demo_hardware_does_not_probe_missing_sensors_or_invent_values(self):
        machine=FakeMachine();machine.fail_i2c=True
        hardware=Hardware(diagram_config(),machine,Clock())
        data=hardware.read()
        for key in ('distance_cm','tilt_deg','voltage','current_a'):self.assertIsNone(data[key])
        self.assertEqual(data['motion_sensor_status'],'not_installed')
        self.assertEqual(set(machine.pins),{5,9,10,18})

    def test_demo_confirmation_limits_and_guarded_default(self):
        for changes in (dict(timed_demo_confirmed=False),dict(motion_mode='unknown'),dict(inspection_ms=5001)):
            c=diagram_config();c.update(changes);machine=FakeMachine()
            with self.subTest(changes=changes),self.assertRaises(ValueError):Hardware(c,machine,Clock())
            self.assertEqual(machine.events,[])
        m=Motion();m.heartbeat(0);m.update(0,dict(ready=True,hazard='normal'))
        self.assertFalse(m.command(0,'arm',{}))

    def start_demo(self):
        machine=FakeMachine();clock=Clock();hardware=Hardware(diagram_config(),machine,clock)
        a,b=Wire.pair();sender=Peer(a,'hazard-test');node=MotionNode(diagram_config(),hardware,Peer(b,'motion-test'))
        def tick(now,hazard='normal',send=True):
            clock.now=now
            if send:
                sender.now=now;sender.send('telemetry',dict(hazard=hazard));sender.flush()
            node.step(now);sender.poll(now)
        for now in range(0,1500,20):tick(now)
        return node,machine,clock,tick

    def test_real_node_demo_mission_hazard_timeout_estop_and_manual_limit(self):
        node,machine,clock,tick=self.start_demo();m=node.motion
        self.assertTrue(m.command(1480,'arm',{}))
        self.assertFalse(m.command(1480,'drive',dict(throttle=.3,steering=0)))
        self.assertTrue(m.command(1480,'arm',{}));self.assertTrue(m.command(1480,'inspect',{}))
        for now in range(1500,7001,20):tick(now)
        self.assertEqual(m.phase,'finished');self.assertFalse(m.armed);self.assertEqual(machine.pwms[5].duty,0)
        self.assertEqual(m.snapshot()['motion_mode'],'timed_demo')
        self.assertEqual(m.snapshot()['manual_throttle_limit'],.2)
        tick(7020);self.assertTrue(m.command(7020,'arm',{}));self.assertTrue(m.command(7020,'inspect',{}))
        tick(7040);tick(7240,'danger');self.assertEqual(m.phase,'ventilate');self.assertEqual(machine.pwms[5].duty,0)
        tick(8260,send=False);self.assertFalse(m.armed);self.assertEqual(machine.pwms[5].duty,0)
        self.assertTrue(m.command(8260,'stop',{}));tick(8280)
        self.assertTrue(m.latched);self.assertFalse(m.armed)

    def test_gateway_exposes_demo_mode_only_from_fresh_motion(self):
        sim=Simulation(timed_demo=True)
        for now in range(0,1501,20):sim.step(now)
        self.assertEqual(sim.gateway.state()['motion_mode'],'timed_demo')
        sim.gateway.motion_at=None
        self.assertIsNone(sim.gateway.state()['motion_mode'])

    def test_demo_manual_expiry_read_error_and_hazard_fault_still_disarm(self):
        for failure in ('expiry','read_error','hazard_fault'):
            node,machine,clock,tick=self.start_demo();m=node.motion
            self.assertTrue(m.command(1480,'arm',{}))
            self.assertTrue(m.command(1480,'drive',dict(throttle=.2,steering=0)))
            tick(1500);self.assertGreater(machine.pwms[5].duty,0)
            if failure=='read_error':
                def broken_read():raise OSError('hardware failure')
                node.hardware.read=broken_read
                tick(1600)
            elif failure=='hazard_fault':tick(1700,'fault')
            else:
                for now in range(1520,2001,20):tick(now)
            self.assertFalse(m.armed);self.assertEqual(machine.pwms[5].duty,0)

    def test_demo_optional_reverse_uses_elapsed_entry_time_and_stop_latches(self):
        m=Motion(allow_retreat=True,motion_mode='timed_demo')
        def tick(now,hazard='normal'):
            m.heartbeat(now);m.update(now,dict(ready=True,hazard=hazard))
        tick(0);self.assertTrue(m.command(0,'arm',{}));self.assertTrue(m.command(0,'inspect',{}));tick(0)
        tick(700,'danger');self.assertEqual((m.phase,m.throttle),('ventilate',0))
        tick(5700,'danger');self.assertEqual((m.phase,m.throttle),('retreat',-.2))
        tick(6400,'danger');self.assertEqual((m.phase,m.throttle),('finished',0));self.assertFalse(m.armed)
        m.command(6400,'stop',{});tick(6500);self.assertTrue(m.latched)
        self.assertFalse(m.command(6500,'arm',{}))

    def test_shared_channel_setup_failure_leaves_drive_inputs_low(self):
        machine=FakeMachine();machine.fail_pwm_at=1
        with self.assertRaises(OSError):MotorBank(diagram_config(),machine)
        self.assertEqual(set(machine.pins),{5,9,10})
        self.assertTrue(all(pin.level==0 for pin in machine.pins.values()))

    def test_shared_layout_requires_explicit_hardwired_standby_before_gpio(self):
        for standby in (None,'gpio'):
            c=diagram_config();c['pins']['motor_standby']=14
            if standby is None:del c['motor_standby_mode']
            else:c['motor_standby_mode']=standby
            machine=FakeMachine()
            with self.subTest(standby=standby):
                with self.assertRaises(ValueError):MotorBank(c,machine)
                self.assertEqual(machine.events,[])

    def test_incompatible_motor_settings_and_zero_demo_deadtime_are_rejected(self):
        for key,value in (('motor_left_pwm_limit',.01),('motor_right_pwm_limit',.1),('motor_left_inverted',True),('motor_right_inverted',False),('motor_reversal_dead_ms',0)):
            c=diagram_config();c[key]=value;machine=FakeMachine()
            with self.subTest(key=key):
                with self.assertRaises(ValueError):MotorBank(c,machine)
                self.assertEqual(machine.events,[])

    def test_unknown_capabilities_cannot_arm_but_can_stop(self):
        for mode in (None,'unknown'):
            sim=Simulation(timed_demo=True)
            for now in range(0,1501,20):sim.step(now)
            sim.gateway.motion['motion_mode']=mode
            headers={'x-operator-token':'demo-token','x-operator-session':'tester','x-command-seq':'0'}
            response=sim.gateway.command(1500,headers,'arm',{})
            with self.subTest(mode=mode):self.assertIn('error',response)
            headers['x-command-seq']='1'
            self.assertTrue(sim.gateway.command(1500,headers,'stop',{}).get('queued'))


if __name__=='__main__':unittest.main()
