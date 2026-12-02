"""Automated Unit & Integration Test Suite (Software Engineering / SDLC)."""

import os
import sys
import unittest
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app as clinic_app
from dsa import PatientQueue, binary_search_by_token, merge_sort_appointments
from models import Admin, Doctor, Patient, build_user_from_row


class TestDSA(unittest.TestCase):
    def test_patient_queue_fifo(self):
        q = PatientQueue()
        self.assertTrue(q.is_empty())
        q.enqueue("PPMNC-1")
        q.enqueue("PPMNC-2")
        self.assertEqual(len(q), 2)
        self.assertEqual(q.peek(), "PPMNC-1")
        self.assertEqual(q.dequeue(), "PPMNC-1")
        self.assertEqual(q.dequeue(), "PPMNC-2")
        self.assertIsNone(q.dequeue())

    def test_merge_sort_appointments(self):
        rows = [
            {"token_number": "T3", "time_slot": "03:00 PM"},
            {"token_number": "T1", "time_slot": "09:30 AM"},
            {"token_number": "T2", "time_slot": "11:00 AM"},
        ]
        sorted_rows = merge_sort_appointments(rows)
        self.assertEqual([r["token_number"] for r in sorted_rows], ["T1", "T2", "T3"])

    def test_binary_search_by_token(self):
        records = [
            {"token_number": "PPMNC-20261202-001"},
            {"token_number": "PPMNC-20261202-002"},
            {"token_number": "PPMNC-20261202-005"},
        ]
        found = binary_search_by_token(records, "PPMNC-20261202-002")
        self.assertIsNotNone(found)
        self.assertEqual(found["token_number"], "PPMNC-20261202-002")
        self.assertIsNone(binary_search_by_token(records, "PPMNC-9999"))


class TestOOPModels(unittest.TestCase):
    def test_polymorphic_user_dashboards(self):
        p = build_user_from_row("patient", {"id": 1, "name": "A", "email": "a@b.com", "password_hash": "x", "phone": "1", "age": 20, "gender": "Male"})
        d = build_user_from_row("doctor", {"id": 2, "name": "B", "email": "b@b.com", "password_hash": "x", "specialization": "Neuro", "qualification": "DM"})
        a = build_user_from_row("admin", {"id": 3, "name": "C", "email": "c@b.com", "password_hash": "x"})
        self.assertIsInstance(p, Patient)
        self.assertIsInstance(d, Doctor)
        self.assertIsInstance(a, Admin)
        self.assertEqual(p.dashboard_endpoint(), "patient_dashboard")
        self.assertEqual(d.dashboard_endpoint(), "doctor_dashboard")
        self.assertEqual(a.dashboard_endpoint(), "admin_dashboard")


class TestWebRoutes(unittest.TestCase):
    def setUp(self):
        self.client = clinic_app.app.test_client()

    def test_homepage_and_live_token_api(self):
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn("Poorna Pragna Medical and Neuro Centre", r.get_data(as_text=True))
        api = self.client.get("/api/live-token")
        self.assertEqual(api.status_code, 200)
        self.assertIn("live_token", api.get_json())

    def test_past_date_rejected_by_slot_api(self):
        yesterday = (date.today() - timedelta(days=1)).isoformat()
        res = self.client.get(f"/api/available-slots?doctor_id=1&date={yesterday}").get_json()
        self.assertFalse(res["available"])

    def test_role_based_access_protection(self):
        r = self.client.get("/admin/dashboard", follow_redirects=False)
        self.assertEqual(r.status_code, 302)
        self.assertIn("/login", r.headers["Location"])


if __name__ == "__main__":
    unittest.main()
