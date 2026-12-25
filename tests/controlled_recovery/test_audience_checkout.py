"""Fast offline shopper contract test. No Docker, network or production credentials.

Run from the repository checkout:
    PYTHONPATH=minishop python tests/controlled_recovery/test_audience_checkout.py
"""
import unittest

from fastapi.testclient import TestClient
from app import create_app, create_demo_app

REQUEST = {"X-MiniShop-Request": "1"}
# Deliberately fake, process-local fixture credential.
SECRET = b"isolated-fixture-credential-not-for-deployment"
AUTH = {"Authorization": "Bearer " + SECRET.decode()}


def private_socket(app):
    async def server(scope, receive, send):
        # Mimic the ASGI scope from Uvicorn's Unix socket, in process only.
        await app({**scope, "server": None}, receive, send)
    return server


class AudienceCheckout(unittest.TestCase):
    def checkout(self, shop):
        response = shop.post("/api/cart/add", headers=REQUEST,
                             json={"product_id": "watch", "quantity": 1})
        self.assertEqual(response.status_code, 200)
        return shop.post("/api/checkout", headers=REQUEST, json={})

    def test_real_http_error_and_clear_fresh_epoch(self):
        original = create_app()
        private = create_demo_app(original.state.metrics, SECRET, sustained_enabled=True)
        with TestClient(original) as shop, TestClient(private_socket(private)) as operator:
            self.assertEqual(shop.get("/health").status_code, 200)
            self.assertEqual(shop.get("/demo/status").status_code, 404)
            self.assertEqual(self.checkout(shop).status_code, 200)
            self.assertEqual(operator.post("/demo/sustain").status_code, 401)
            self.assertEqual(operator.post("/demo/sustain", headers=AUTH).status_code, 200)
            failed = self.checkout(shop)
            self.assertEqual(failed.status_code, 500)
            self.assertIn("Checkout failed", failed.json()["detail"])
            self.assertEqual(shop.get("/api/cart").json()["item_count"], 1)
            self.assertEqual(operator.post("/demo/probe", headers=AUTH).status_code, 500)
            self.assertEqual(operator.get("/demo/status", headers=AUTH).json()["armed"], True)
            # Re-creation proves the in-memory fault does not persist into a fresh app.
            # This is NOT an actual container restart or a test of the detector.
            with TestClient(create_app()) as fresh:
                recovered = self.checkout(fresh)
                self.assertEqual(recovered.status_code, 200)
                self.assertTrue(recovered.json()["simulated"])
            # The emergency stop also clears the original process-local fault.
            self.assertEqual(operator.post("/demo/disable", headers=AUTH).status_code, 200)
            self.assertEqual(shop.post("/api/checkout", headers=REQUEST, json={}).status_code, 200)


if __name__ == "__main__":
    unittest.main()
