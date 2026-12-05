import unittest
from firmware.shared.telemetry import options,Mailbox,current_feeds,owned_run

class GatewayCloudTests(unittest.TestCase):
    def test_gateway_cloud_supported_without_motion_or_browser_credentials(self):
        c=dict(role='gateway',cloud=dict(enabled=True,wifi_ssid='ssid',wifi_password='pw',username='user',key='key'))
        self.assertIsNotNone(options(c));c['role']='motion';self.assertIsNone(options(c))

    def test_installed_fan_in_disabled_bench_is_not_reported_off(self):
        from firmware.shared.telemetry import feeds
        self.assertEqual(feeds(dict(hazard='unavailable',fan_installed=True,fan=None,bench=True))['fan-status'],'OUTPUT_DISABLED')

    def test_selected_fan_test_reports_commanded_on_off_without_changing_sensor_bench(self):
        from firmware.shared.telemetry import feeds
        state=dict(hazard='unavailable',fan_installed=True,fan=True,bench=True,
                   sensor_status=dict(fan=dict(state='commanded_only',age_ms=None)))
        self.assertEqual(feeds(state)['fan-status'],'ON')
        state['fan']=False;self.assertEqual(feeds(state)['fan-status'],'OFF')
        state['sensor_status']['fan']['state']='output_disabled'
        self.assertEqual(feeds(state)['fan-status'],'OUTPUT_DISABLED')

    def test_gateway_snapshot_expires_before_publication(self):
        box=Mailbox(lambda a,b:a-b)
        box.offer(100,dict(hazard='normal',fan=True,source_max_age_ms=200,temperature_c=23,sensors={}))
        self.assertEqual(current_feeds(box.latest,299,box.diff)['temperature'],23)
        with self.assertRaises(OSError):current_feeds(box.latest,301,box.diff)

    def test_cloud_cleanup_cannot_deactivate_gateway_radio(self):
        import firmware.shared.telemetry as t
        from unittest.mock import patch
        class Box:running=True
        class Lock:
            def acquire(self,*args):return True
            def release(self):pass
        class Network:
            class WLAN:
                IF_STA=0
                def __init__(self,*args):pass
                def active(self,value):raise AssertionError('cloud deactivated local radio')
        with patch.object(t,'schedule',return_value=None):
            owned_run(Box(),Lock(),None,Network,lambda:None,deactivate_station=False)

if __name__=='__main__':unittest.main()
