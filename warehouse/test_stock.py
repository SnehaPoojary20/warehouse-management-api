import os
from datetime import timedelta
from io import StringIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.utils import timezone
from rest_framework.test import APITestCase

from warehouse import services
from warehouse.models import DailyOccupancy, Location, Pallet, UserProfile

U = get_user_model()
ENV = {
    "EVAL_ADMIN_USERNAME": "e_admin", "EVAL_ADMIN_PASSWORD": "Admin-pass-1234",
    "EVAL_AUDITOR_USERNAME": "e_aud", "EVAL_AUDITOR_PASSWORD": "Audit-pass-1234",
    "EVAL_TECHNICIAN_USERNAME": "e_tech", "EVAL_TECHNICIAN_PASSWORD": "Tech-pass-12345",
}


def seed(env=ENV):
    with mock.patch.dict(os.environ, env):
        call_command("seed_demo", stdout=StringIO())


class SeedTests(APITestCase):
    def test_seed_is_idempotent_and_complete(self):
        seed()
        seed()
        self.assertEqual(Location.objects.count(), 25)
        self.assertEqual(Location.objects.get(is_transfer_point=True).label, "A1")
        self.assertEqual(U.objects.count(), 3)
        self.assertEqual(UserProfile.objects.count(), 3)
        self.assertEqual(Pallet.objects.count(), 8)
        self.assertEqual(DailyOccupancy.objects.count(), 7)

    def test_reseed_updates_password_but_keeps_other_data(self):
        seed()
        extra = Pallet.objects.create(pallet_number="X", barcode="X", item_name="x", quantity=1,
                                      location=Location.objects.get(label="D5"))
        seed({**ENV, "EVAL_ADMIN_PASSWORD": "Changed-pass-123"})
        self.assertTrue(U.objects.get(username="e_admin").check_password("Changed-pass-123"))
        self.assertTrue(Pallet.objects.filter(pk=extra.pk).exists())


class HistoryTests(APITestCase):
    def test_missing_days_carry_forward_previous_value(self):
        today = timezone.localdate()
        DailyOccupancy.objects.create(date=today - timedelta(days=10), occupied=5, free=19)
        DailyOccupancy.objects.create(date=today - timedelta(days=3), occupied=8, free=16)
        history = services.occupancy_history(7)
        self.assertEqual([h["occupied_count"] for h in history], [5, 5, 5, 8, 8, 8, 0])  # today = live (0)
        self.assertEqual(history[-1]["date"], today.isoformat())
        self.assertTrue(all(h["total_capacity"] == 24 for h in history))


class StockTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        seed()

    def login(self, who):
        user, pw = {"admin": ("e_admin", ENV["EVAL_ADMIN_PASSWORD"]),
                    "auditor": ("e_aud", ENV["EVAL_AUDITOR_PASSWORD"]),
                    "tech": ("e_tech", ENV["EVAL_TECHNICIAN_PASSWORD"])}[who]
        r = self.client.post("/api/auth/login/", {"username": user, "password": pw}, format="json")
        self.client.credentials(HTTP_AUTHORIZATION="Token " + r.data["token"])

    def load(self, **kw):
        body = {"pallet_number": "PAL-9", "barcode": "B-9", "product_name": "Widgets",
                "quantity": 5, "destination_location": "D2"}
        body.update(kw)
        return self.client.post("/api/operations/load/", body, format="json")

    def unload(self, code):
        return self.client.post("/api/operations/unload/", {"location": code}, format="json")

    def test_everything_needs_login(self):
        for url in ("/api/warehouse/map/", "/api/shuttle/", "/api/dashboard/occupancy/", "/api/me/"):
            self.assertEqual(self.client.get(url).status_code, 401)

    def test_map_shape_for_all_roles(self):
        for who in ("admin", "auditor", "tech"):
            self.login(who)
            r = self.client.get("/api/warehouse/map/")
            self.assertEqual(r.status_code, 200)
            self.assertEqual(len(r.data["locations"]), 25)
            self.assertEqual(r.data["occupied_count"] + r.data["free_count"], 24)
            by_code = {l["code"]: l for l in r.data["locations"]}
            self.assertTrue(by_code["A1"]["is_transfer_point"])
            self.assertFalse(by_code["A1"]["is_occupied"])
            b1 = by_code["B1"]
            self.assertTrue(b1["is_occupied"])
            self.assertEqual(set(b1["pallet"]) >= {"id", "pallet_number", "barcode", "product_name", "quantity"}, True)
            self.assertIsNone(by_code["D2"]["pallet"])

    def test_shuttle_shape(self):
        self.login("tech")
        r = self.client.get("/api/shuttle/")
        self.assertEqual(r.data, {"identifier": "SHUTTLE-01", "status": "idle", "battery_percentage": 87})

    def test_load_success_updates_map_and_history(self):
        self.login("tech")
        r = self.load()
        self.assertEqual(r.status_code, 201, r.data)
        m = self.client.get("/api/warehouse/map/").data
        d2 = {l["code"]: l for l in m["locations"]}["D2"]
        self.assertTrue(d2["is_occupied"])
        self.assertEqual(d2["pallet"]["product_name"], "Widgets")
        self.assertEqual(m["occupied_count"], 9)
        self.login("auditor")
        d = self.client.get("/api/dashboard/occupancy/").data
        self.assertEqual(d["current"], {"occupied_count": 9, "free_count": 15, "total_capacity": 24})
        self.assertEqual(d["history"][-1]["occupied_count"], 9)

    def test_load_validation_returns_readable_messages(self):
        self.login("tech")
        cases = [
            ({"destination_location": "A1"}, 400),
            ({"destination_location": "B1"}, 409),
            ({"destination_location": "Z9"}, 400),
            ({"quantity": 0}, 400),
            ({"quantity": -3}, 400),
            ({"pallet_number": "PAL-1001"}, 400),
            ({"barcode": "8901000000011"}, 400),
            ({"product_name": "   "}, 400),
        ]
        for override, expected in cases:
            r = self.load(**override)
            self.assertEqual(r.status_code, expected, (override, r.data))
            self.assertIsInstance(r.data["detail"], str)
        self.assertEqual(Pallet.objects.filter(location__isnull=False).count(), 8)  # nothing saved

    def test_lowercase_destination_accepted(self):
        self.login("tech")
        self.assertEqual(self.load(destination_location="d2").status_code, 201)

    def test_auditor_cannot_operate(self):
        self.login("auditor")
        self.assertEqual(self.load().status_code, 403)
        self.assertEqual(self.unload("B1").status_code, 403)

    def test_admin_can_operate(self):
        self.login("admin")
        self.assertEqual(self.load().status_code, 201)
        self.assertEqual(self.unload("D2").status_code, 200)

    def test_dashboard_is_auditor_or_admin_only(self):
        self.login("tech")
        self.assertEqual(self.client.get("/api/dashboard/occupancy/").status_code, 403)
        for who in ("auditor", "admin"):
            self.login(who)
            d = self.client.get("/api/dashboard/occupancy/").data
            self.assertEqual(len(d["history"]), 7)
            self.assertEqual(d["current"]["occupied_count"], 8)
            self.assertEqual(len(d["pallets"]), 8)

    def test_unload_rules_and_reuse_of_pallet_number(self):
        self.login("tech")
        r = self.unload("B1")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self.unload("B1").status_code, 409)   # already empty
        self.assertEqual(self.unload("A1").status_code, 400)   # transfer point
        self.assertEqual(self.unload("Z9").status_code, 404)
        self.assertEqual(self.client.get("/api/warehouse/map/").data["occupied_count"], 7)
        # number + barcode are reusable once the pallet has left
        self.assertEqual(self.load(pallet_number="PAL-1001", barcode="8901000000011",
                                   destination_location="B1").status_code, 201)