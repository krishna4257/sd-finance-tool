import unittest
import json
from unittest.mock import patch, MagicMock
from app import app, generate_mobile_token
from services.mobile_service import resolve_app_version_name, VERSION_CODE_TO_NAME

class TestDeviceAppVersionTracking(unittest.TestCase):
    def setUp(self):
        self.app = app
        self.app.config['TESTING'] = True
        self.app.config['WTF_CSRF_ENABLED'] = False
        self.client = app.test_client()

    def test_resolve_app_version_name(self):
        # Known codes
        self.assertEqual(resolve_app_version_name(27), "1.2.4")
        self.assertEqual(resolve_app_version_name(26), "1.2.3")
        self.assertEqual(resolve_app_version_name(24), "1.2.1")
        self.assertEqual(resolve_app_version_name(22), "1.1.9")
        
        # Heuristic fallback for future builds
        self.assertEqual(resolve_app_version_name(28), "1.2.5")
        
        # Explicit passed string
        self.assertEqual(resolve_app_version_name(27, "1.2.4"), "1.2.4")
        self.assertEqual(resolve_app_version_name(27, "v1.2.4"), "v1.2.4")
        
        # Invalid / 0
        self.assertIsNone(resolve_app_version_name(0))
        self.assertIsNone(resolve_app_version_name(-1))

    @patch("app.get_pg_connection")
    def test_version_check_updates_device_version(self, mock_conn):
        token = generate_mobile_token(10, "EMP010")
        mock_cur = MagicMock()
        mock_conn.return_value.cursor.return_value = mock_cur
        
        # Mock employee is_active, user is_active, device is_active
        mock_cur.fetchone.side_effect = [
            (True,),   # employee is_active
            (True,),   # users is_active
            (True,),   # user_devices is_active (dev_match)
        ]

        res = self.client.get(
            "/api/mobile/app/version?current_version_code=26&device_id=test-device-uuid-1234",
            headers={"X-Mobile-Token": token},
            base_url="https://localhost"
        )
        self.assertEqual(res.status_code, 200)

        # Verify SQL execute was called to update user_devices with app_version_code and app_version_name
        update_calls = [
            call for call in mock_cur.execute.call_args_list 
            if "UPDATE user_devices" in str(call) and "app_version_code" in str(call)
        ]
        self.assertTrue(len(update_calls) > 0, "Expected UPDATE user_devices with app_version_code")
        
        # Verify the args passed to UPDATE user_devices
        found_code_26 = False
        for c in update_calls:
            args = c[0]
            if len(args) > 1 and (26 in args[1] or "1.2.3" in args[1]):
                found_code_26 = True
                break
        self.assertTrue(found_code_26, "Expected version code 26 or name '1.2.3' in SQL update parameters")

    @patch("routes.fleet_telemetry_controller.get_pg_connection")
    def test_fleet_users_list_includes_version_info(self, mock_conn):
        mock_cur = MagicMock()
        mock_conn.return_value.cursor.return_value = mock_cur

        # Mock 1. users, 2. user_devices, 3. PENDING check, 4. villages
        mock_cur.fetchall.side_effect = [
            # 1. users
            [(1, "jayakrishna", "EMP001", True, None, None, "EMP001", "Karri Jaya Krishna Reddy", "admin", "8142558888", None)],
            # 2. user_devices:
            # (user_id, device_id, device_model, last_active, is_active, lat, lng, spd, hdg, acc, bat, chg, gps, is_locked, app_ver_name, app_ver_code)
            [(1, "dev-uuid-1", "Realme RMX3933 (Android 16)", None, True, 16.9, 81.7, 0.0, 0.0, 5.0, 85, False, "active", False, "1.2.3", 26)],
            # 3. PENDING
            [],
            # 4. villages
            []
        ]

        with self.client.session_transaction() as sess:
            sess["user_id"] = 1
            sess["level"] = "admin"

        res = self.client.get("/api/admin/mobile_users/list")
        self.assertEqual(res.status_code, 200)
        data = json.loads(res.data)
        self.assertTrue(data.get("success"))
        users = data.get("users", [])
        self.assertEqual(len(users), 1)
        user = users[0]
        self.assertEqual(user.get("app_version_name"), "1.2.3")
        self.assertEqual(user.get("app_version_code"), 26)
        
        devices = user.get("devices", [])
        self.assertEqual(len(devices), 1)
        self.assertEqual(devices[0].get("app_version_name"), "1.2.3")
        self.assertEqual(devices[0].get("app_version_code"), 26)

if __name__ == "__main__":
    unittest.main()
