#!/usr/bin/env python3
"""Pay SpecStream per call in USDC with x402: no sign up, no API key.

The flow, for any of the endpoints listed at https://api.specstream.ai/.well-known/x402:

1. Send the request with no key. The server answers 402 with a PAYMENT-REQUIRED header.
2. Pick the `exact` offer on Base (eip155:8453) and sign an EIP-3009 TransferWithAuthorization
   for its amount, payable to its payTo address. Signing moves nothing.
3. Send the same request again with the signed payment in PAYMENT-SIGNATURE.
4. The answer comes back with a PAYMENT-RESPONSE header naming the settle transaction.

Everything here is standard library except the signature itself, which uses eth-account:

    pip install eth-account
    export X402_PRIVATE_KEY=0x...   # a wallet holding USDC on Base
    python3 x402_client.py authority '{"domain": "stripe.com"}'
    python3 x402_client.py web-search '{"q": "who founded Stripe"}'
    python3 x402_client.py authority '{"domain": "stripe.com"}' --dry-run
"""

import base64
import json
import os
import secrets
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

API = "https://api.specstream.ai"
MANIFEST_URL = API + "/.well-known/x402"
BASE = "eip155:8453"
USDC_BASE = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"
UA = "x402-web-data-agent/1.0"

TRANSFER_TYPES = {
    "TransferWithAuthorization": [
        {"name": "from", "type": "address"},
        {"name": "to", "type": "address"},
        {"name": "value", "type": "uint256"},
        {"name": "validAfter", "type": "uint256"},
        {"name": "validBefore", "type": "uint256"},
        {"name": "nonce", "type": "bytes32"},
    ]
}


def b64json(obj):
    return base64.b64encode(json.dumps(obj, separators=(",", ":")).encode()).decode()


def unb64json(value):
    return json.loads(base64.b64decode(value.strip() + "=" * (-len(value.strip()) % 4)))


def fetch_manifest(url=MANIFEST_URL, timeout=20):
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


def endpoints(manifest):
    """One row per paid endpoint: name, method, url, Base price in USD and an example input."""
    rows = []
    for res in manifest.get("resources", []):
        offer = pick_offer(res.get("accepts", []))
        info = ((res.get("extensions") or {}).get("bazaar") or {}).get("info") or {}
        inp = info.get("input") or {}
        rows.append({
            "name": res["url"].rstrip("/").rsplit("/", 1)[-1],
            "method": res["method"],
            "url": res["url"],
            "price_usd": int(offer["amount"]) / 1e6 if offer else None,
            "example": inp.get("body") or inp.get("queryParams") or {},
        })
    return rows


def pick_offer(accepts, network=BASE, scheme="exact"):
    for offer in accepts:
        if offer.get("scheme") == scheme and offer.get("network") == network:
            return offer
    return None


def chain_id(network):
    return int(network.split(":", 1)[1])


def build_authorization(offer, payer, now=None, nonce=None):
    now = int(time.time()) if now is None else now
    return {
        "from": payer,
        "to": offer["payTo"],
        "value": str(offer["amount"]),
        "validAfter": str(now - 600),
        "validBefore": str(now + int(offer["maxTimeoutSeconds"])),
        "nonce": nonce or "0x" + secrets.token_hex(32),
    }


def typed_data(offer, authorization):
    """The EIP-712 message USDC's transferWithAuthorization checks."""
    extra = offer.get("extra") or {}
    return {
        "domain": {
            "name": extra.get("name", "USD Coin"),
            "version": extra.get("version", "2"),
            "chainId": chain_id(offer["network"]),
            "verifyingContract": offer["asset"],
        },
        "types": TRANSFER_TYPES,
        "primaryType": "TransferWithAuthorization",
        "message": {
            "from": authorization["from"],
            "to": authorization["to"],
            "value": int(authorization["value"]),
            "validAfter": int(authorization["validAfter"]),
            "validBefore": int(authorization["validBefore"]),
            "nonce": bytes.fromhex(authorization["nonce"][2:]),
        },
    }


def payment_header(challenge, offer, authorization, signature):
    """The PAYMENT-SIGNATURE value: x402 v2 payload, base64 JSON."""
    payload = {
        "x402Version": challenge.get("x402Version", 2),
        "resource": challenge.get("resource"),
        "accepted": offer,
        "payload": {"signature": signature, "authorization": authorization},
    }
    if challenge.get("extensions"):
        payload["extensions"] = challenge["extensions"]
    return b64json(payload)


def sign(private_key, offer):
    """Sign the authorization with eth-account. Returns (authorization, signature)."""
    from eth_account import Account

    acct = Account.from_key(private_key)
    auth = build_authorization(offer, acct.address)
    td = typed_data(offer, auth)
    signed = Account.sign_typed_data(private_key, td["domain"], td["types"], td["message"])
    return auth, "0x" + bytes(signed.signature).hex()


def request(method, url, body=None, headers=None, timeout=60):
    headers = dict(headers or {}, **{"User-Agent": UA, "Accept": "application/json"})
    data = None
    if method == "GET" and body:
        url = url + "?" + urllib.parse.urlencode(body)
    elif body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, dict(resp.headers), resp.read()
    except urllib.error.HTTPError as err:
        return err.code, dict(err.headers), err.read()


def get_header(headers, name):
    for k, v in headers.items():
        if k.lower() == name.lower():
            return v
    return None


def pay_and_call(method, url, body, private_key, dry_run=False):
    status, headers, raw = request(method, url, body)
    if status != 402:
        return status, headers, raw
    challenge = unb64json(get_header(headers, "PAYMENT-REQUIRED"))
    offer = pick_offer(challenge["accepts"])
    if offer is None:
        raise SystemExit("No exact offer on Base in this challenge.")
    auth, signature = sign(private_key, offer)
    header = payment_header(challenge, offer, auth, signature)
    if dry_run:
        return 0, {"PAYMENT-SIGNATURE": header}, json.dumps({"would_pay_usd": int(offer["amount"]) / 1e6, "authorization": auth}).encode()
    return request(method, url, body, {"PAYMENT-SIGNATURE": header})


def resolve(name, manifest):
    for row in endpoints(manifest):
        if row["name"] == name or row["url"] == name:
            return row
    raise SystemExit("Unknown endpoint {!r}. Run discover_x402.py for the list.".format(name))


def main(argv):
    if len(argv) < 1:
        print(__doc__)
        return 2
    dry = "--dry-run" in argv
    args = [a for a in argv if a != "--dry-run"]
    row = resolve(args[0], fetch_manifest())
    body = json.loads(args[1]) if len(args) > 1 else row["example"]
    key = os.environ.get("X402_PRIVATE_KEY")
    if not key:
        if not dry:
            raise SystemExit("Set X402_PRIVATE_KEY to a wallet holding USDC on Base, or pass --dry-run.")
        key = "0x" + secrets.token_hex(32)
    status, headers, raw = pay_and_call(row["method"], row["url"], body, key, dry_run=dry)
    receipt = get_header(headers, "PAYMENT-RESPONSE")
    if receipt:
        print("settled:", json.dumps(unb64json(receipt)), file=sys.stderr)
    print(raw.decode("utf-8", "replace"))
    return 0 if status in (0, 200) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
