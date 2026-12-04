import json
import unittest
from unittest.mock import MagicMock, patch

from app import app, generate_mobile_token


class TestPhase2MobileCustomerReview(unittest.TestCase):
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
    def test_mobile_customers_includes_needs_review(self, mock_user, mock_village, mock_conn):
        mock_user.return_value = self.active_user
        mock_cur = MagicMock()
        mock_conn.return_value.cursor.return_value = mock_cur
        mock_cur.description = [
            ("cid",),
            ("ano",),
            ("name",),
            ("vid",),
            ("needs_review",),
            ("has_aadhaar_front",),
            ("has_aadhaar_back",),
            ("has_house_photo",),
        ]
        mock_cur.fetchall.return_value = [
            (101, 12, "Flagged Customer", 11001, True, True, False, True),
        ]

        res = self.client.get("/api/mobile/customers?vid=11001", headers=self.headers)
        self.assertEqual(res.status_code, 200)
        cust = res.get_json()["customers"][0]
        self.assertTrue(cust["needs_review"])

    @patch("routes.mobile_api_routes.audit_log")
    @patch("routes.mobile_api_routes.get_resolved_pg_conn")
    @patch("routes.mobile_api_routes.check_user_village_access", return_value=True)
    @patch("app.get_active_mobile_user")
    def test_toggle_review_true_and_false(self, mock_user, mock_village, mock_conn, mock_audit):
        mock_user.return_value = self.active_user
        mock_cur = MagicMock()
        mock_conn.return_value.cursor.return_value = mock_cur
        mock_cur.fetchone.return_value = (777,)

        res_on = self.client.post(
            "/api/mobile/customer/toggle_review",
            data=json.dumps({"vid": 11001, "ano": 12, "needs_review": True}),
            content_type="application/json",
            headers=self.headers,
        )
        self.assertEqual(res_on.status_code, 200)
        self.assertTrue(res_on.get_json()["success"])
        self.assertTrue(res_on.get_json()["needs_review"])

        res_off = self.client.post(
            "/api/mobile/customer/toggle_review",
            data=json.dumps({"vid": 11001, "ano": 12, "needs_review": False}),
            content_type="application/json",
            headers=self.headers,
        )
        self.assertEqual(res_off.status_code, 200)
        self.assertTrue(res_off.get_json()["success"])
        self.assertFalse(res_off.get_json()["needs_review"])

        # Missing payload field -> 400
        res_bad = self.client.post(
            "/api/mobile/customer/toggle_review",
            data=json.dumps({"vid": 11001, "ano": 12}),
            content_type="application/json",
            headers=self.headers,
        )
        self.assertEqual(res_bad.status_code, 400)

    @patch("routes.mobile_api_routes.get_resolved_pg_conn")
    @patch("routes.mobile_api_routes.check_user_village_access", return_value=False)
    @patch("app.get_active_mobile_user")
    def test_toggle_review_denies_unauthorized_village(self, mock_user, mock_village, mock_conn):
        mock_user.return_value = self.active_user
        res = self.client.post(
            "/api/mobile/customer/toggle_review",
            data=json.dumps({"vid": 99999, "ano": 12, "needs_review": True}),
            content_type="application/json",
            headers=self.headers,
        )
        self.assertEqual(res.status_code, 403)


if __name__ == "__main__":
    unittest.main()
