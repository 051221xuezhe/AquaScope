import unittest

import httpx

from backend.main import app


class ProjectTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        )
        self.addAsyncCleanup(self.client.aclose)

    async def test_health(self):
        result = await self.client.get("/api/health")
        self.assertEqual(result.status_code, 200)
        self.assertFalse(result.json()["model_loaded"])

    async def test_index(self):
        response = await self.client.get("/api/datasets/fmpd")
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertEqual(result["images"], 293)
        self.assertEqual(result["candidate_images"], 203)
        self.assertEqual(result["target_boxes"], 1439)
        self.assertEqual(result["non_target_boxes"], 1723)
