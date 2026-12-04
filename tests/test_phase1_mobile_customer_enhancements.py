import unittest
import json
from unittest.mock import patch, MagicMock
from app import app, generate_mobile_token


class TestPhase1MobileCustomerEnhancements(unittest.TestCase):
    def setUp(self):
        self.app = app
        self.app.config["TESTING"] = True
        self.app.config["WTF_CSRF_ENABLED"] = False
        self.client = app.test_client()
        self.token = generate_mobile_token(user_id=10, eid=5)
        self.headers = {"X-Mobile-Token": self.token}
        self.active_user = {
            "user_id": 10,
            "username": "field_agent",
            "eid": 5,
            "level": "j",
            "is_active": True,
        }

    @patch("routes.mobile_api_routes.get_resolved_pg_conn")
    @patch("app.check_user_village_access", return_value=True)
    @patch("app.get_active_mobile_user")
    def test_mobile_customers_includes_doc_flags(self, mock_user, mock_village, mock_conn):
        mock_user.return_value = self.active_user
        mock_cur = MagicMock()
        mock_conn.return_value.cursor.return_value = mock_cur

        mock_cur.description = [
            ("cid",), ("ano",), ("name",), ("vid",),
            ("has_aadhaar_front",), ("has_aadhaar_back",), ("has_house_photo",),
        ]
        mock_cur.fetchall.return_value = [
            (101, 12, "Test Customer", 11001, True, False, True),
        ]

        res = self.client.get("/api/mobile/customers?vid=11001", headers=self.headers)
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(len(data["customers"]), 1)
        cust = data["customers"][0]
        self.assertTrue(cust["has_aadhaar_front"])
        self.assertFalse(cust["has_aadhaar_back"])
        self.assertTrue(cust["has_house_photo"])

    @patch("routes.mobile_api_routes.get_resolved_pg_conn")
    @patch("routes.mobile_api_routes.check_user_village_access", return_value=True)
    @patch("app.get_active_mobile_user")
    def test_get_customer_doc_on_demand_bytes(self, mock_user, mock_village, mock_conn):
        mock_user.return_value = self.active_user
        mock_cur = MagicMock()
        mock_conn.return_value.cursor.return_value = mock_cur

        # Invalid doc_type -> 400
        res_bad = self.client.get("/api/mobile/customer_docs/11001/12/invalid_col", headers=self.headers)
        self.assertEqual(res_bad.status_code, 400)

        # Found in customer_docs
        fake_jpeg = b"\xff\xd8\xff\xe0fakejpeg"
        mock_cur.fetchone.return_value = (fake_jpeg,)
        res_ok = self.client.get("/api/mobile/customer_docs/11001/12/house_photo", headers=self.headers)
        self.assertEqual(res_ok.status_code, 200)
        self.assertEqual(res_ok.mimetype, "image/jpeg")
        self.assertEqual(res_ok.data, fake_jpeg)

        # Not found in either table -> 404
        mock_cur.fetchone.side_effect = [None, None]
        res_missing = self.client.get("/api/mobile/customer_docs/11001/12/aadhaar_front_pic", headers=self.headers)
        self.assertEqual(res_missing.status_code, 404)

    @patch("routes.mobile_api_routes.audit_log")
    @patch("routes.mobile_api_routes.get_resolved_pg_conn")
    @patch("routes.mobile_api_routes.check_user_village_access", return_value=True)
    @patch("app.get_active_mobile_user")
    def test_update_notes_and_location(self, mock_user, mock_village, mock_conn, mock_audit):
        mock_user.return_value = self.active_user
        mock_cur = MagicMock()
        mock_conn.return_value.cursor.return_value = mock_cur
        mock_cur.fetchone.return_value = (555,)

        res_note = self.client.post(
            "/api/mobile/customer/update_notes",
            data=json.dumps({"vid": 11001, "ano": 12, "notes": "Call after 6 PM"}),
            content_type="application/json",
            headers=self.headers,
        )
        self.assertEqual(res_note.status_code, 200)
        self.assertTrue(res_note.get_json()["success"])
        self.assertEqual(res_note.get_json()["notes"], "Call after 6 PM")

        # Zero/invalid GPS rejected
        res_bad_gps = self.client.post(
            "/api/mobile/customer/update_location",
            data=json.dumps({"vid": 11001, "ano": 12, "latitude": 0.0, "longitude": 0.0}),
            content_type="application/json",
            headers=self.headers,
        )
        self.assertEqual(res_bad_gps.status_code, 400)

        # Valid GPS accepted
        res_ok_gps = self.client.post(
            "/api/mobile/customer/update_location",
            data=json.dumps({"vid": 11001, "ano": 12, "latitude": 16.9345, "longitude": 81.9541}),
            content_type="application/json",
            headers=self.headers,
        )
        self.assertEqual(res_ok_gps.status_code, 200)
        self.assertTrue(res_ok_gps.get_json()["success"])


if __name__ == "__main__":
    unittest.main()
