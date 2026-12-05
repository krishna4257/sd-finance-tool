import json
import unittest
from unittest.mock import MagicMock, patch

from app import app, generate_mobile_token


class TestPaymentBatchResilience(unittest.TestCase):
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

    @patch("routes.mobile_api_routes.audit_log")
    @patch("routes.mobile_api_routes.get_resolved_pg_conn")
    @patch("routes.mobile_api_routes.check_user_village_access", return_value=True)
    @patch("app.check_user_village_access", return_value=True)
    @patch("app.get_active_mobile_user")
    def test_mixed_valid_and_invalid_items_in_batch_preserves_valid(
        self, mock_user, mock_app_village, mock_route_village, mock_conn, mock_audit
    ):
        mock_user.return_value = self.active_user
        mock_cur = MagicMock()
        mock_conn.return_value.cursor.return_value = mock_cur
        mock_cur.fetchone.return_value = None

        payload = {
            "vid": 11001,
            "eid": 5,
            "device_id": "dev-1",
            "payments": [
                {
                    "local_uuid": "uuid-valid-1",
                    "ano": 12,
                    "vid": 11001,
                    "eid": 0,  # legacy missing eid backfilled safely
                    "amt": 500,
                    "payment_date": "2026-12-05",
                    "payment_type": "cash",
                },
                {
                    "local_uuid": "uuid-bad-zero",
                    "ano": 13,
                    "vid": 11001,
                    "eid": 5,
                    "amt": 0,  # invalid <= 0
                    "payment_date": "2026-12-05",
                    "payment_type": "cash",
                },
                {
                    "local_uuid": "uuid-bad-eid",
                    "ano": 14,
                    "vid": 11001,
                    "eid": 99,  # mismatched eid
                    "amt": 400,
                    "payment_date": "2026-12-05",
                    "payment_type": "cash",
                },
            ],
        }

        res = self.client.post(
            "/api/mobile/payment_feed_batch",
            data=json.dumps(payload),
            content_type="application/json",
            headers=self.headers,
        )
        self.assertEqual(res.status_code, 200)
        body = res.get_json()
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["payments_received"], 1)
        self.assertEqual(body["accepted_uuids"], ["uuid-valid-1"])
        self.assertEqual(len(body["rejected"]), 2)


if __name__ == "__main__":
    unittest.main()
