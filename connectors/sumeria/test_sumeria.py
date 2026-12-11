"""Tests des fonctions pures du connecteur Sumeria : python3 -I -m unittest test_sumeria (dans ce dossier)."""

import datetime as dt
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sumeria as s  # noqa: E402

ME = "emitter-me"


def item(ident, amount, created, emitter=ME, receiver="other", status="completed", **extra):
    return {"id": ident, "amount": amount, "created_at": created, "status": status,
            "emitter": {"id": emitter}, "receiver": {"id": receiver}, "title": f"op {ident}", **extra}


class Dates(unittest.TestCase):
    def test_paris_midnight(self):
        self.assertEqual(s.local_date("2026-03-01T23:30:00Z"), dt.date(2026, 3, 2))

    def test_naive_and_plain(self):
        self.assertEqual(s.local_date("2026-03-01T10:00:00"), dt.date(2026, 3, 1))
        self.assertEqual(s.local_date("2026-03-01"), dt.date(2026, 3, 1))

    def test_garbage(self):
        self.assertIsNone(s.local_date(None))
        self.assertIsNone(s.local_date("hier"))


class Convention(unittest.TestCase):
    def test_balance_proves_side_convention(self):
        items = [item(1, 100, "2026-01-01", emitter="bank", receiver=ME), item(2, 30, "2026-01-02")]
        self.assertEqual(s.choose_convention(items, ME, 70.0)[0], "sens")

    def test_balance_proves_raw_convention(self):
        items = [item(1, 100, "2026-01-01", emitter="bank", receiver=ME), item(2, -30, "2026-01-02")]
        self.assertEqual(s.choose_convention(items, ME, 70.0)[0], "brut")

    def test_negative_amounts_mean_signed_without_proof(self):
        items = [item(1, -5, "2026-01-01")]
        self.assertEqual(s.choose_convention(items, ME, 999.0)[0], "brut")

    def test_all_positive_without_proof_uses_side(self):
        items = [item(1, 5, "2026-01-01")]
        self.assertEqual(s.choose_convention(items, ME, None)[0], "sens")

    def test_transfer_to_self_is_incoming(self):
        amounts = s.signed_amounts([item(1, 10, "2026-01-01", emitter=ME, receiver=ME)], ME)
        self.assertEqual(amounts["sens"], [10.0])

    def test_flat_ids(self):
        flat = {"id": 1, "amount": "12,50", "created_at": "2026-01-01", "emitter_id": ME, "receiver_id": "x"}
        self.assertEqual(s.signed_amounts([flat], ME)["sens"], [-12.5])


class Operations(unittest.TestCase):
    def test_filters_and_keys(self):
        items = [
            item("a", 10, "2026-02-01"),
            item("b", 10, "2026-02-01", status="CANCELED"),
            item("c", 0, "2026-02-01"),
            item("d", 10, "2025-12-31"),
            item("a", 10, "2026-02-01"),
            item("", 10, "2026-02-01"),
        ]
        ops = s.operations(items, ME, "sens", dt.date(2026, 1, 1))
        self.assertEqual([op.key for op in ops], ["sumeria:a"])
        self.assertEqual(ops[0].amount, -10.0)

    def test_key_fits_hook(self):
        op = s.operations([item("x" * 200, 1, "2026-02-01")], ME, "brut", dt.date(2026, 1, 1))[0]
        self.assertLessEqual(len(op.key), s.HOOK_MAX_KEY)

    def test_description(self):
        self.assertEqual(s.describe({"user_label": "  Loyer  ", "title": "X"}), "Loyer")
        self.assertEqual(s.describe({"title": "", "subtitle": "Carte"}), "Carte")
        self.assertEqual(s.describe({}), "Opération Sumeria")
        self.assertEqual(len(s.describe({"title": "y" * 400})), s.DESCRIPTION_MAX)

    def test_sorted_by_date(self):
        ops = s.operations([item("2", 1, "2026-02-02"), item("1", 1, "2026-02-01")], ME, "brut", dt.date(2026, 1, 1))
        self.assertEqual([op.key for op in ops], ["sumeria:1", "sumeria:2"])


class Misc(unittest.TestCase):
    def test_account_type(self):
        self.assertEqual(s.account_type({"type": "main", "subtype": "current"}), "CHECKING")
        self.assertEqual(s.account_type({"type": "pocket", "subtype": ""}), "SAVINGS")
        self.assertEqual(s.account_type({"type": "account", "subtype": "savings"}), "SAVINGS")

    def test_query_shape(self):
        q = s.history_query(ME, 200)
        self.assertEqual(q["from"], 200)
        self.assertEqual(q["size"], s.PAGE_SIZE)
        self.assertIn(ME, json.dumps(q))

    def test_state_roundtrip_is_private(self):
        with tempfile.TemporaryDirectory() as tmp:
            s.STATE_FILE = Path(tmp) / "state" / "sumeria.json"
            self.assertEqual(s.load_state(), {"accounts": {}})
            s.save_state({"accounts": {"1": {"picsou_id": 4}}})
            self.assertEqual(s.load_state()["accounts"]["1"]["picsou_id"], 4)
            self.assertEqual(os.stat(s.STATE_FILE).st_mode & 0o777, 0o600)


class FakeResponse:
    def __init__(self, status, body=None, headers=None):
        self.status_code, self._body, self.headers = status, body, headers or {}
        self.text = json.dumps(body)

    def json(self):
        return self._body


class FakePicsou:
    """Imite /mcp et /mcp/hooks/transactions tels que Picsou 1.3.10 les sert."""

    def __init__(self):
        self.calls, self.rows, self.throttle = [], {}, 0

    def post(self, path, json=None, headers=None):
        self.calls.append((path, json, headers))
        if self.throttle:
            self.throttle -= 1
            return FakeResponse(429)
        if path == "/mcp/hooks/transactions":
            if json["accountId"] != 7:
                return FakeResponse(404, {"message": "not found"})
            key = json["idempotencyKey"]
            known = key in self.rows
            self.rows[key] = json
            return FakeResponse(200 if known else 201, {"transaction": {}})
        if json.get("method") == "initialize":
            return FakeResponse(200, {"result": {}}, {"mcp-session-id": "S1"})
        assert headers["mcp-session-id"] == "S1"
        if "id" not in json:
            return FakeResponse(202)
        name = json["params"]["name"]
        if name == "list_accounts":
            text, err = s.json.dumps([{"id": 7, "name": "Sumeria"}]), False
        elif name == "create_manual_account":
            text, err = s.json.dumps({"id": 9, **json["params"]["arguments"]}), False
        else:
            text, err = "Account not found", True
        return FakeResponse(200, {"result": {"content": [{"type": "text", "text": text}], "isError": err}})


class PicsouClient(unittest.TestCase):
    def setUp(self):
        self.fake = FakePicsou()
        self.p = s.Picsou("http://app:8080", "psk_x", http=self.fake)
        s.time.sleep = lambda _: None

    def test_session_then_tools(self):
        self.assertEqual(list(self.p.accounts()), [7])
        self.assertEqual(self.p.tool("create_manual_account", name="N", type="CHECKING")["id"], 9)
        inits = [c for c in self.fake.calls if c[1].get("method") == "initialize"]
        self.assertEqual(len(inits), 1)

    def test_tool_error(self):
        with self.assertRaises(s.Stop):
            self.p.tool("add_balance_snapshot", accountId=1, balance=1, date="2026-01-01")

    def test_hook_idempotent(self):
        op = s.Operation("sumeria:1", dt.date(2026, 1, 2), -12.5, "Café", "completed")
        self.assertTrue(self.p.add(7, op))
        self.assertFalse(self.p.add(7, op))
        sent = self.fake.rows["sumeria:1"]
        self.assertEqual((sent["date"], sent["amount"], sent["currency"]), ("2026-01-02", -12.5, "EUR"))

    def test_hook_missing_account(self):
        op = s.Operation("sumeria:1", dt.date(2026, 1, 2), 1.0, "x", "")
        with self.assertRaises(s.Stop):
            self.p.add(8, op)

    def test_rate_limit_retry(self):
        self.fake.throttle = 2
        op = s.Operation("sumeria:2", dt.date(2026, 1, 2), 1.0, "x", "")
        self.assertTrue(self.p.add(7, op))


if __name__ == "__main__":
    unittest.main()
