import base64
import json
import os
import unittest

import discover_x402
import x402_client as c

OFFER = {
    "scheme": "exact", "network": "eip155:8453", "asset": "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",
    "amount": "2000", "payTo": "0x3BaE2D472340982C40004933bc042b600a37541d", "maxTimeoutSeconds": 300,
    "extra": {"name": "USD Coin", "version": "2"},
}
ARB = dict(OFFER, network="eip155:42161", asset="0xaf88d065e77c8cC2239327C5EDb3A432268e5831")
MANIFEST = {
    "x402Version": 2,
    "resources": [
        {"url": "https://api.specstream.ai/v1/x402/authority", "method": "POST", "accepts": [ARB, OFFER],
         "extensions": {"bazaar": {"info": {"input": {"body": {"domain": "stripe.com"}}}}}},
        {"url": "https://api.specstream.ai/v1/web-search", "method": "GET", "accepts": [dict(OFFER, amount="7000")],
         "extensions": {"bazaar": {"info": {"input": {"queryParams": {"q": "who founded Stripe"}}}}}},
        {"url": "https://api.specstream.ai/v1/data/dora/subprocessors", "method": "GET", "accepts": [dict(OFFER, amount="50000")]},
    ],
}
PAYER = "0x80E1d0987cEF61DB660c619FDf2B27A7168be4ED"


class ManifestTests(unittest.TestCase):
    def test_endpoint_rows(self):
        rows = c.endpoints(MANIFEST)
        self.assertEqual([r["name"] for r in rows], ["authority", "web-search", "subprocessors"])
        self.assertEqual([r["price_usd"] for r in rows], [0.002, 0.007, 0.05])

    def test_examples_from_bazaar(self):
        rows = c.endpoints(MANIFEST)
        self.assertEqual(rows[0]["example"], {"domain": "stripe.com"})
        self.assertEqual(rows[1]["example"], {"q": "who founded Stripe"})
        self.assertEqual(rows[2]["example"], {})

    def test_pick_base_offer(self):
        self.assertEqual(c.pick_offer([ARB, OFFER])["network"], "eip155:8453")
        self.assertIsNone(c.pick_offer([ARB]))
        self.assertIsNone(c.pick_offer([dict(OFFER, scheme="upto")]))

    def test_dora_check_input(self):
        self.assertEqual(discover_x402.CHECK_INPUT["/v1/data/dora/subprocessors"], {"domain": "stripe.com"})


class PaymentTests(unittest.TestCase):
    def test_base64_round_trip(self):
        self.assertEqual(c.unb64json(c.b64json({"a": 1, "b": [2]})), {"a": 1, "b": [2]})
        unpadded = base64.b64encode(b'{"x":1}').decode().rstrip("=")
        self.assertEqual(c.unb64json(unpadded), {"x": 1})

    def test_authorization_window(self):
        auth = c.build_authorization(OFFER, PAYER, now=1_000_000)
        self.assertEqual(auth["to"], OFFER["payTo"])
        self.assertEqual(auth["value"], "2000")
        self.assertEqual((auth["validAfter"], auth["validBefore"]), ("999400", "1000300"))
        self.assertEqual(len(auth["nonce"]), 66)

    def test_nonces_are_unique(self):
        self.assertNotEqual(c.build_authorization(OFFER, PAYER)["nonce"], c.build_authorization(OFFER, PAYER)["nonce"])

    def test_typed_data_domain(self):
        td = c.typed_data(OFFER, c.build_authorization(OFFER, PAYER, now=1))
        self.assertEqual(td["domain"], {"name": "USD Coin", "version": "2", "chainId": 8453,
                                        "verifyingContract": OFFER["asset"]})
        self.assertEqual(td["primaryType"], "TransferWithAuthorization")
        self.assertEqual(len(td["message"]["nonce"]), 32)
        self.assertEqual(td["message"]["value"], 2000)

    def test_payment_header_shape(self):
        challenge = {"x402Version": 2, "resource": {"url": "https://api.specstream.ai/v1/x402/authority"},
                     "accepts": [OFFER], "extensions": {"bazaar": {}}}
        auth = c.build_authorization(OFFER, PAYER, now=1)
        payload = c.unb64json(c.payment_header(challenge, OFFER, auth, "0xabc"))
        self.assertEqual(payload["x402Version"], 2)
        self.assertEqual(payload["accepted"], OFFER)
        self.assertEqual(payload["payload"], {"signature": "0xabc", "authorization": auth})
        self.assertEqual(payload["resource"]["url"], challenge["resource"]["url"])
        self.assertIn("extensions", payload)

    def test_header_lookup_is_case_insensitive(self):
        self.assertEqual(c.get_header({"payment-required": "x"}, "PAYMENT-REQUIRED"), "x")
        self.assertIsNone(c.get_header({}, "PAYMENT-RESPONSE"))

    def test_signature_recovers_payer(self):
        try:
            from eth_account import Account
            from eth_account.messages import encode_typed_data
        except ImportError:
            self.skipTest("pip install eth-account to run the signature test")
        key = "0x" + "42" * 32
        auth, sig = c.sign(key, OFFER)
        td = c.typed_data(OFFER, auth)
        msg = encode_typed_data(td["domain"], td["types"], td["message"])
        self.assertEqual(Account.recover_message(msg, signature=sig), Account.from_key(key).address)
        self.assertEqual(auth["from"], Account.from_key(key).address)


@unittest.skipUnless(os.environ.get("X402_LIVE"), "set X402_LIVE=1 to check the live manifest")
class LiveTests(unittest.TestCase):
    def test_live_manifest_has_eighteen_endpoints(self):
        rows = c.endpoints(c.fetch_manifest())
        self.assertEqual(len(rows), 18)
        self.assertTrue(all(r["price_usd"] for r in rows))


if __name__ == "__main__":
    unittest.main()
