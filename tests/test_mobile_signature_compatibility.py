import hashlib
import hmac
import json
import os
import unittest
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

from app import app, generate_mobile_token
from security.mobile_auth import (
    _canonical_json_dart,
    get_mobile_queue_hmac_secret,
    verify_queue_integrity,
    verify_signed_payload_signature,
)


def _sign(payload_dict, secret, body_str=None):
    canonical = body_str if body_str is not None else _canonical_json_dart(payload_dict)
    return hmac.new(
        secret.encode("utf-8"),
        canonical.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


class TestMobileSignatureCompatibility(unittest.TestCase):
    def setUp(self):
        app.config["TESTING"] = True
        app.config["WTF_CSRF_ENABLED"] = False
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

    def test_unset_hmac_secret_with_secret_key_uses_mobile_compatible_fallback(self):
        with patch.dict(
            os.environ,
            {"SECRET_KEY": "unrelated-flask-session-secret-key-hex"},
            clear=True,
        ):
            self.assertEqual(get_mobile_queue_hmac_secret(), "dev-mobile-queue-secret")

    def test_dart_unicode_and_float_canonicalization_matches(self):
        secret = "dev-mobile-queue-secret"
        now_iso = datetime.now(timezone.utc).isoformat()
        signed_payload = {
            "type": "customer_create",
            "eid": 5,
            "vid": 110102,
            "nonce": "nonce-utf8",
            "timestamp": now_iso,
            "idempotency_key": "idem-utf8",
            "payload": {
                "ano": 2548,
                "name": "రాము PRAVEEN",
                "notes": "Collect ₹1000 weekly • test",
                "total_amount": 25000.0,
                "cutting_amount": 0.0,
                "latitude": 16.937635,
                "longitude": 0.000001,
            },
        }
        # Exact Dart jsonEncode formatting: UTF-8 literals + fixed decimal for 0.000001
        dart_canonical = (
            '{"eid":5,"idempotency_key":"idem-utf8","nonce":"nonce-utf8","payload":{'
            '"ano":2548,"cutting_amount":0.0,"latitude":16.937635,"longitude":0.000001,'
            '"name":"రాము PRAVEEN","notes":"Collect ₹1000 weekly • test","total_amount":25000.0},'
            f'"timestamp":"{now_iso}","type":"customer_create","vid":110102}}'
        )
        sig = _sign(signed_payload, secret, body_str=dart_canonical)
        self.assertTrue(verify_signed_payload_signature(signed_payload, sig, signing_secret=secret))

        # Forged signature must still fail
        self.assertFalse(
            verify_signed_payload_signature(signed_payload, "0" * 64, signing_secret=secret)
        )

        # Verify legacy ensure_ascii=True JSON also passes with same secret
        ascii_canonical = json.dumps(
            signed_payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True
        )
        ascii_sig = _sign(signed_payload, secret, body_str=ascii_canonical)
        self.assertTrue(
            verify_signed_payload_signature(signed_payload, ascii_sig, signing_secret=secret)
        )

    def test_verify_queue_integrity_accepts_dart_utf8_payload(self):
        with patch.dict(
            os.environ,
            {"MOBILE_QUEUE_HMAC_SECRET": "dev-mobile-queue-secret"},
            clear=False,
        ):
            now_iso = datetime.now(timezone.utc).isoformat()
            signed_payload = {
                "type": "customer_create",
                "eid": 5,
                "vid": 110102,
                "nonce": "nonce-q",
                "timestamp": now_iso,
                "idempotency_key": "idem-q",
                "payload": {"name": "M PRAVEEN", "notes": "₹500 advance"},
            }
            envelope = {
                **signed_payload,
                "signature": _sign(signed_payload, "dev-mobile-queue-secret"),
            }
            ok, err = verify_queue_integrity(envelope, {"eid": 5})
            self.assertTrue(ok)
            self.assertIsNone(err)

    @patch("routes.mobile_api_routes.audit_log")
    @patch("routes.mobile_api_routes.register_mobile_request_integrity", return_value=(True, "accepted"))
    @patch("routes.mobile_api_routes.get_resolved_pg_conn")
    @patch("routes.mobile_api_routes.check_user_village_access", return_value=True)
    @patch("app.get_active_mobile_user")
    def test_customer_feed_accepts_dart_utf8_customer_and_rejects_bad_signature(
        self, mock_user, mock_village, mock_conn, mock_integrity, mock_audit
    ):
        mock_user.return_value = self.active_user
        mock_cur = MagicMock()
        mock_cur.fetchone.return_value = None
        mock_conn.return_value.cursor.return_value = mock_cur

        now_iso = datetime.now(timezone.utc).isoformat()
        signed_payload = {
            "type": "customer_create",
            "eid": 5,
            "vid": 110102,
            "nonce": "nonce-cf",
            "timestamp": now_iso,
            "idempotency_key": "idem-cf",
            "payload": {
                "ano": 2548,
                "name": "M PRAVEEN KUMAR",
                "vid": 110102,
                "eid": 5,
                "start_date": "2026-12-05",
                "end_date": "2027-05-29",
                "total_amount": 25000.0,
                "base_amount": 20000.0,
                "cutting_amount": 0.0,
                "interest_amount": 5000.0,
                "paid_amount": 0.0,
                "balance_amount": 25000.0,
                "installment_amount": 1000.0,
                "type": "W",
                "period": 25,
                "pano": "",
                "aadhaar_number": None,
                "notes": "Paid ₹500 booking",
                "latitude": 16.937635,
                "longitude": 81.954159,
                "status": "open",
                "phone_number": "8985123456",
                "customer_rating": 100.0,
            },
        }
        with patch.dict(
            os.environ,
            {"MOBILE_QUEUE_HMAC_SECRET": "dev-mobile-queue-secret"},
            clear=False,
        ):
            envelope = {
                **signed_payload,
                "local_uuid": "uuid-cf-1",
                "device_id": "dev-1",
                "gps_accuracy": 0,
                "status": "pending",
                "signature": _sign(signed_payload, "dev-mobile-queue-secret"),
            }
            res_ok = self.client.post(
                "/api/mobile/customer_feed",
                headers=self.headers,
                data={"payload": json.dumps(envelope, ensure_ascii=False)},
            )
            self.assertEqual(res_ok.status_code, 200, res_ok.data)
            self.assertEqual(res_ok.get_json().get("status"), "ok")

            bad_envelope = {**envelope, "signature": "forged" + "0" * 58}
            res_bad = self.client.post(
                "/api/mobile/customer_feed",
                headers=self.headers,
                data={"payload": json.dumps(bad_envelope, ensure_ascii=False)},
            )
            self.assertEqual(res_bad.status_code, 400)
            self.assertEqual(res_bad.get_json().get("error"), "invalid signature")

    @patch("routes.mobile_api_routes.audit_log")
    @patch("routes.mobile_api_routes.register_mobile_request_integrity", return_value=(True, "accepted"))
    @patch("routes.mobile_api_routes.get_resolved_pg_conn")
    @patch("routes.mobile_api_routes.check_user_village_access", return_value=True)
    @patch("app.get_active_mobile_user")
    def test_close_account_feed_accepts_dart_utf8_closure(
        self, mock_user, mock_village, mock_conn, mock_integrity, mock_audit
    ):
        mock_user.return_value = self.active_user
        mock_cur = MagicMock()
        mock_cur.fetchone.return_value = None
        mock_conn.return_value.cursor.return_value = mock_cur

        now_iso = datetime.now(timezone.utc).isoformat()
        signed_payload = {
            "type": "account_close",
            "eid": 5,
            "vid": 110102,
            "nonce": "nonce-cl",
            "timestamp": now_iso,
            "idempotency_key": "idem-cl",
            "payload": {
                "ano": 2548,
                "vid": 110102,
                "eid": 5,
                "action": "close",
                "discount_amount": 0.0,
                "notes": "Settled ₹25000",
            },
        }
        with patch.dict(
            os.environ,
            {"MOBILE_QUEUE_HMAC_SECRET": "dev-mobile-queue-secret"},
            clear=False,
        ):
            envelope = {
                **signed_payload,
                "local_uuid": "uuid-cl-1",
                "device_id": "dev-1",
                "signature": _sign(signed_payload, "dev-mobile-queue-secret"),
            }
            res_ok = self.client.post(
                "/api/mobile/close_account_feed",
                headers=self.headers,
                data={"payload": json.dumps(envelope, ensure_ascii=False)},
            )
            self.assertEqual(res_ok.status_code, 200, res_ok.data)
            self.assertTrue(res_ok.get_json().get("success"))

            bad_envelope = {**envelope, "signature": "forged" + "0" * 58}
            res_bad = self.client.post(
                "/api/mobile/close_account_feed",
                headers=self.headers,
                data={"payload": json.dumps(bad_envelope, ensure_ascii=False)},
            )
            self.assertEqual(res_bad.status_code, 400)
            self.assertEqual(res_bad.get_json().get("error"), "invalid signature")


if __name__ == "__main__":
    unittest.main()
