"""Only fresh, valid close range measurements inhibit forward RC throttle."""
import unittest
from test_control_stream import Hardware,command,config
from firmware.shared.stream import StreamRover


class ForwardObstacleTests(unittest.TestCase):
    def rover(self,distance=4,age=0,valid=True,sampled=100):
        hardware=Hardware();rover=StreamRover(config(),hardware)
        hardware.readings=dict(temperature_c=23,gas_raw=1000,distance_cm=distance,
                               distance_valid=valid,distance_age_ms=age)
        rover.telemetry.local=dict(hardware.readings);rover.telemetry.last_sample=sampled
        return rover,hardware

    def drive(self,rover,hardware,now=100,seq=1,throttle=.5):
        rover.receive(command(seq,enabled=True,throttle=throttle,steering=.3,fan=True),now)
        rover.step(now)
        return hardware.applied[-1]

    def test_valid_distance_below_five_blocks_only_forward_throttle(self):
        rover,hardware=self.rover()
        state,fan=self.drive(rover,hardware)
        self.assertEqual(state['throttle'],0)
        self.assertEqual(state['reason'],'obstacle')
        self.assertEqual(state['steering'],.3);self.assertTrue(state['armed']);self.assertTrue(fan)
        state,_=self.drive(rover,hardware,seq=2,throttle=-.5)
        self.assertEqual(state['throttle'],-.5,'reverse remains available to back away')

    def test_five_centimetres_is_clear_and_existing_endpoints_are_preserved(self):
        for distance,want in ((2,0),(4.999,0),(5,.5),(5.001,.5),(450,.5)):
            with self.subTest(distance=distance):
                rover,hardware=self.rover(distance)
                self.assertEqual(self.drive(rover,hardware)[0]['throttle'],want)

    def test_missing_invalid_or_stale_reading_does_not_block_forward(self):
        for patch in (dict(distance=None),dict(distance=float('nan')),dict(distance=1),dict(valid=False),
                      dict(age=None),dict(age=True),dict(age=-1),dict(age=501),dict(sampled=None)):
            with self.subTest(patch=patch):
                rover,hardware=self.rover(**patch)
                self.assertEqual(self.drive(rover,hardware)[0]['throttle'],.5)

    def test_distance_age_includes_elapsed_time_since_sampling_and_wrap(self):
        rover,hardware=self.rover(age=450,sampled=50)
        self.assertEqual(self.drive(rover,hardware,now=100)[0]['throttle'],0)
        self.assertEqual(self.drive(rover,hardware,now=101,seq=2)[0]['throttle'],.5)
        rover,hardware=self.rover(age=450,sampled=(1<<30)-50)
        self.assertEqual(self.drive(rover,hardware,now=0)[0]['throttle'],0)

    def test_new_close_sample_stops_a_held_command_without_waiting_for_another_packet(self):
        rover,hardware=self.rover(distance=10)
        self.drive(rover,hardware)
        hardware.readings['distance_cm']=4
        rover.sample(150)
        self.assertEqual(hardware.applied[-1][0]['throttle'],0)
        self.assertEqual(rover.state(150)['last_control_seq'],1)
        hardware.readings['distance_cm']=6
        rover.sample(200)
        self.assertEqual(hardware.applied[-1][0]['throttle'],.5)

    def test_obstacle_check_does_not_renew_timeout_or_clear_emergency_stop(self):
        rover,hardware=self.rover(distance=10)
        self.drive(rover,hardware)
        rover.step(600)
        self.assertFalse(hardware.applied[-1][0]['armed'])
        rover.receive(command(2,stop=True),650);rover.step(650)
        self.drive(rover,hardware,now=700,seq=3)
        self.assertTrue(hardware.applied[-1][0]['latched'])
        self.assertEqual(hardware.applied[-1][0]['throttle'],0)
