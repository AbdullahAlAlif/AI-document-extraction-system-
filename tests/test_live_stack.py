"""Opt-in end-to-end test against a running Compose stack."""
import os
import time
from uuid import uuid4

import httpx
import pytest

URL = os.getenv("INTEGRATION_API_URL")
pytestmark = pytest.mark.skipif(not URL, reason="Set INTEGRATION_API_URL to test a running stack")


def test_live_queue_validation_and_retry():
    number = "TEST-" + uuid4().hex
    data = ("Invoice Number,Invoice Date,Supplier,Customer,Currency,Subtotal,Tax,Total,Description,Quantity,Unit Price,Amount\n"
            f"{number},2025-04-18,Integration Test,Customer,USD,100,10,110,Item,2,50,100\n").encode()

    def wait(client, doc_id):
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            response = client.get(f"/documents/{doc_id}/status")
            response.raise_for_status()
            status = response.json()["status"]
            if status in {"completed", "needs_review", "failed"}:
                return status
            time.sleep(1)
        pytest.fail("Document processing timed out")

    with httpx.Client(base_url=URL.rstrip("/"), timeout=30) as client:
        def upload(content):
            response = client.post("/documents/upload", files={"files": ("test.csv", content, "text/csv")})
            response.raise_for_status()
            return response.json()["documents"][0]["id"]

        first = upload(data)
        assert wait(client, first) == "completed"
        duplicate = upload(data)
        assert wait(client, duplicate) == "needs_review"
        result = client.get(f"/documents/{duplicate}").json()
        assert any(x["rule"] == "duplicate_invoice" for x in result["invoices"][0]["validation_errors"])
        response = client.post(f"/documents/{duplicate}/reprocess")
        response.raise_for_status()
        assert wait(client, duplicate) == "needs_review"
