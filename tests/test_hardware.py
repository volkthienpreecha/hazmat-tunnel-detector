import unittest
from hardware_fakes import config
from firmware.shared.hardware import validate_config, tmp36_c, imu_decode, power_decode
class HardwareTests(unittest.TestCase):
    def test_missing_and_conflicting_pins(self):
        with self.assertRaises(ValueError):validate_config({'role':'motion','pins':{}})
        c=config();validate_config(c)
        c['pins']['echo']=c['pins']['trig']
        with self.assertRaises(ValueError):validate_config(c)
    def test_temperature_and_signed_imu(self):
        self.assertAlmostEqual(tmp36_c(750000),25)
        data=b'\x00\x00\x00\x00\x00\x40'
        self.assertAlmostEqual(imu_decode(data)[2],.999424,places=5)
    def test_power_units(self):
        v,a=power_decode(16000,1000,.1)
        self.assertAlmostEqual(v,8);self.assertAlmostEqual(a,.1)
