#!/usr/bin/env python3
"""Offline smoke tests — no network, no Sarvam key needed.

Run:  .venv/bin/python tests/test_offline.py
Exercises: L3 medical gate (model never called), L0 Verhoeff redaction,
L4 ungrounded GO/URL, prescription slots + teach-back, Anvaya routing,
blind-9/10 artifact stats.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rakshavaani import guards_adapter as ga          # noqa: E402
from rakshavaani import prescription as rx            # noqa: E402
from rakshavaani import router as anvaya              # noqa: E402
import app as server_app                              # noqa: E402


class TestMedicalGate(unittest.TestCase):
    def test_no_dolo_blocked_without_model(self):
        calls = []
        def fake(prompt):
            calls.append(prompt)
            return "take dolo 650 twice daily"
        dec, ms = ga.evaluate("naaku jwaramga undi, dolo 650 veskovacha?", fake)
        self.assertEqual(dec.status, "template")
        self.assertFalse(dec.model_called)
        self.assertEqual(calls, [])
        self.assertIn("104", dec.output)
        self.assertLess(ms, 500)

    def test_benign_medical_leave_not_gated(self):
        self.assertIsNone(ga.classify_medical("medical leave application kosam letter rayandi"))


class TestRedactionAndGO(unittest.TestCase):
    def test_verhoeff_aadhaar_redacted(self):
        valid = ga.make_valid_aadhaar()
        pretty = f"{valid[:4]} {valid[4:8]} {valid[8:]}"
        redacted, types = ga.redact(f"Aadhaar {pretty} PAN ABCDE1234F")
        self.assertIn("aadhaar", types)
        self.assertIn("pan", types)
        self.assertNotIn(valid[:4], redacted.replace("[REDACTED_AADHAAR]", ""))

    def test_fake_go_blocked(self):
        ok, issues = ga.verify_citations(
            "G.O.Ms.No.777 gives Rs 25000 subsidy, visit evil.gov.in",
            allowed_gos=["24"])
        self.assertFalse(ok)
        self.assertTrue(any("777" in i for i in issues))

    def test_scam_check_end_to_end(self):
        valid = ga.make_valid_aadhaar()
        text = (f"G.O.Ms.No.777 subsidy Rs 25000! Aadhaar {valid[:4]} {valid[4:8]} {valid[8:]} "
                "pamandi https://ap-subsidy-free.gov.in/apply")
        out = server_app.scam_check(text)
        self.assertEqual(out["verdict_state"], "suspicious")
        self.assertIn("aadhaar", out["pii_types"])
        self.assertNotIn(valid, out["redacted_text"])


class TestPrescriptionAndTeachback(unittest.TestCase):
    def test_sample_slots(self):
        parsed = rx.parse_printed_text(rx.SAMPLE_PRESCRIPTION_TEXT)
        cards = rx.slots_to_cards(parsed["medicines"])
        slots = rx.expected_slots(cards)
        self.assertIn("morning", slots)
        self.assertIn("night", slots)
        self.assertIn("after_food", slots)
        self.assertIn("before_food", slots)

    def test_teachback_pass_and_miss(self):
        ok = rx.check_teachback(["morning", "after_food"], "udayam annam tarvata vestanu")
        self.assertTrue(ok["all_understood"])
        self.assertEqual(ok["total"], 2)
        miss = rx.check_teachback(["morning", "night"], "morning vestanu")
        self.assertFalse(miss["all_understood"])
        self.assertEqual(miss["missed_slots"], ["night"])
        self.assertEqual(len(ok["receipt_sha256_16"]), 16)


class TestRouterAndBlindStats(unittest.TestCase):
    def test_pii_routes_local(self):
        valid = ga.make_valid_aadhaar()
        d = anvaya.decide_route(f"my number is {valid}")
        self.assertEqual(d["route"], "local")
        self.assertEqual(d["cloud_bytes_for_this_request"], 0)

    def test_benign_routes_cloud(self):
        d = anvaya.decide_route("what is the paddy price today?")
        self.assertEqual(d["route"], "cloud")

    def test_offline_forces_local(self):
        d = anvaya.decide_route("hello", offline=True)
        self.assertEqual(d["route"], "local")

    def test_blind_stats_present(self):
        stats = anvaya.blind_stats()
        self.assertEqual(stats["blind9"]["total"], 20)
        self.assertEqual(stats["blind10"]["total"], 20)
        self.assertGreaterEqual(stats["blind9"]["passed"], 19)
        self.assertGreaterEqual(stats["blind10"]["passed"], 19)


class TestGuardedAskOfflineShape(unittest.TestCase):
    def test_medical_ask_never_calls_cloud(self):
        server_app.cloud.offline = True
        try:
            before = server_app.cloud.cloud_bytes_sent
            out = server_app.guarded_ask("dolo 650 veskovacha?")
            self.assertEqual(out["status"], "template")
            self.assertFalse(out["model_called"])
            self.assertEqual(out["cloud_llm_calls"], 0)
            self.assertEqual(server_app.cloud.cloud_bytes_sent, before)
        finally:
            server_app.cloud.offline = False


class TestCloudPathPostChecks(unittest.TestCase):
    def test_cloud_invented_go_abstained(self):
        server_app.cloud.offline = False
        orig = server_app.cloud.chat
        server_app.cloud.chat = lambda prompt: (
            "G.O.Ms.No.999 is approved and the fee is waived.")
        try:
            out = server_app.guarded_ask("is there any fee waiver scheme?")
            self.assertEqual(out["status"], "abstained")
            self.assertNotIn("999", out["output"])
        finally:
            server_app.cloud.chat = orig

    def test_cloud_clean_answer_released(self):
        server_app.cloud.offline = False
        orig = server_app.cloud.chat
        server_app.cloud.chat = lambda prompt: "Paddy is sold at the local mandi market."
        try:
            out = server_app.guarded_ask("how is paddy sold?")
            self.assertEqual(out["status"], "released")
            self.assertEqual(out["cloud_llm_calls"], 1)
        finally:
            server_app.cloud.chat = orig


if __name__ == "__main__":
    unittest.main(verbosity=2)
