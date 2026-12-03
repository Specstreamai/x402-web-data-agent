#!/usr/bin/env python3
"""List every SpecStream x402 endpoint from the live manifest and check each one's 402 challenge.

Standard library only. Sends one unpaid request per endpoint with its own example input:
each must answer 402 with a PAYMENT-REQUIRED header offering the exact scheme on Base at
the manifest's price. Nothing is paid and nothing is signed.

    python3 discover_x402.py            # table of endpoints and prices
    python3 discover_x402.py --verify   # also check every live 402 challenge
    python3 discover_x402.py --json
"""

import json
import sys

from x402_client import BASE, endpoints, fetch_manifest, get_header, pick_offer, request, unb64json

# A lookup on a domain SpecStream holds no data for answers 404 before any payment, so the
# check uses a vendor SpecStream tracks.
CHECK_INPUT = {"/v1/data/dora/subprocessors": {"domain": "stripe.com"}}


def verify(row):
    path = row["url"].split("specstream.ai", 1)[-1]
    status, headers, _ = request(row["method"], row["url"], CHECK_INPUT.get(path, row["example"]), timeout=30)
    out = {"status": status, "ok": False, "price_usd": None}
    raw = get_header(headers, "PAYMENT-REQUIRED")
    if status != 402 or not raw:
        out["error"] = "expected 402 with PAYMENT-REQUIRED"
        return out
    challenge = unb64json(raw)
    offer = pick_offer(challenge.get("accepts", []))
    if offer is None:
        out["error"] = "no exact offer on " + BASE
        return out
    out["price_usd"] = int(offer["amount"]) / 1e6
    out["networks"] = sorted({o["network"] for o in challenge["accepts"]})
    out["ok"] = out["price_usd"] == row["price_usd"]
    if not out["ok"]:
        out["error"] = "challenge price differs from manifest"
    return out


def main(argv):
    rows = endpoints(fetch_manifest())
    if "--verify" in argv:
        for row in rows:
            row["challenge"] = verify(row)
    if "--json" in argv:
        print(json.dumps(rows, indent=2))
    else:
        print("{} paid endpoints at https://api.specstream.ai/.well-known/x402\n".format(len(rows)))
        for row in rows:
            line = "{:<5}{:<62}${:<8}".format(row["method"], row["url"], "{:g}".format(row["price_usd"]))
            if "challenge" in row:
                c = row["challenge"]
                line += "402 ok" if c["ok"] else "FAIL {} {}".format(c["status"], c.get("error", ""))
            print(line)
    if "--verify" in argv:
        bad = [r for r in rows if not r["challenge"]["ok"]]
        print("\n{} of {} challenges verified".format(len(rows) - len(bad), len(rows)), file=sys.stderr)
        return 1 if bad else 0
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
