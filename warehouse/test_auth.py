from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

from warehouse.models import UserProfile

U = get_user_model()
PW = "Passw0rd-long-1"


def mk(name, role):
    user = U.objects.create_user(name, password=PW)
    UserProfile.objects.create(user=user, role=role)
    return user


class AuthTests(APITestCase):
    def setUp(self):
        mk("a", "admin")
        mk("t", "technician")
        mk("au", "auditor")

    def login(self, name, password=PW):
        return self.client.post("/api/auth/login/", {"username": name, "password": password}, format="json")

    def auth(self, name):
        self.client.credentials(HTTP_AUTHORIZATION="Token " + self.login(name).data["token"])

    def test_health_is_open(self):
        self.assertEqual(self.client.get("/health/").status_code, 200)

    def test_login_returns_user_with_uppercase_role_and_token(self):
        r = self.login("t")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["role"], "TECHNICIAN")
        self.assertEqual(r.data["username"], "t")
        self.assertTrue(r.data["token"])

    def test_bad_login(self):
        r = self.login("t", "wrong")
        self.assertEqual(r.status_code, 401)
        self.assertIsInstance(r.data["detail"], str)

    def test_me_requires_login(self):
        self.assertEqual(self.client.get("/api/me/").status_code, 401)
        self.auth("au")
        self.assertEqual(self.client.get("/api/me/").data["role"], "AUDITOR")

    def test_users_are_admin_only(self):
        for name in ("t", "au"):
            self.auth(name)
            self.assertEqual(self.client.get("/api/users/").status_code, 403)
            self.assertEqual(self.client.post("/api/users/", {}, format="json").status_code, 403)
        self.auth("a")
        r = self.client.get("/api/users/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.data), 3)

    def test_admin_user_lifecycle(self):
        self.auth("a")
        body = {"username": "n", "password": "Another-Pass-77", "role": "AUDITOR"}
        r = self.client.post("/api/users/", body, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["role"], "AUDITOR")
        uid = r.data["id"]

        dup = self.client.post("/api/users/", body, format="json")
        self.assertEqual(dup.status_code, 400)
        self.assertIsInstance(dup.data["detail"], str)  # UI shows this string

        self.assertEqual(self.client.patch(f"/api/users/{uid}/", {"role": "TECHNICIAN"}, format="json").data["role"], "TECHNICIAN")
        self.assertEqual(self.client.patch(f"/api/users/{uid}/", {"password": "Brand-New-Pass-9"}, format="json").status_code, 200)
        self.assertEqual(self.client.patch(f"/api/users/{uid}/", {"username": "renamed"}, format="json").data["username"], "renamed")
        self.assertEqual(self.client.patch(f"/api/users/{uid}/", {}, format="json").status_code, 400)

        self.client.credentials()
        self.assertEqual(self.login("renamed", "Brand-New-Pass-9").status_code, 200)
        self.auth("a")
        self.assertEqual(self.client.delete(f"/api/users/{uid}/").status_code, 204)
        self.client.credentials()
        self.assertEqual(self.login("renamed", "Brand-New-Pass-9").status_code, 401)

    def test_validation_errors_are_readable_strings(self):
        self.auth("a")
        r = self.client.post("/api/users/", {"username": "x", "password": "has space 12345", "role": "AUDITOR"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("spaces", r.data["detail"])
        r = self.client.post("/api/users/", {"username": "x", "password": "Another-Pass-77", "role": "BOSS"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("Role", r.data["detail"])

    def test_admin_cannot_remove_or_demote_self(self):
        self.auth("a")
        me = self.client.get("/api/me/").data["id"]
        self.assertEqual(self.client.delete(f"/api/users/{me}/").status_code, 400)
        self.assertEqual(self.client.patch(f"/api/users/{me}/", {"role": "AUDITOR"}, format="json").status_code, 400)

    def test_role_change_forces_relogin(self):
        token = self.login("t").data["token"]
        old = "Token " + token
        self.client.credentials(HTTP_AUTHORIZATION=old)
        tid = self.client.get("/api/me/").data["id"]
        self.auth("a")
        self.client.patch(f"/api/users/{tid}/", {"role": "AUDITOR"}, format="json")
        self.client.credentials(HTTP_AUTHORIZATION=old)
        self.assertEqual(self.client.get("/api/me/").status_code, 401)

    def test_logout_invalidates_token(self):
        self.auth("a")
        self.assertEqual(self.client.post("/api/auth/logout/").status_code, 204)
        self.assertEqual(self.client.get("/api/me/").status_code, 401)