# x402 web data agent

[![SpecStream Authority](https://api.specstream.ai/v1/badge/authority?domain=specstream.ai)](https://specstream.ai/tools/backlink-checker?domain=specstream.ai)
[![License: MIT](https://img.shields.io/badge/license-MIT-black.svg)](LICENSE)

Your agent pays for live web data the moment it needs it: no sign up, no API key, no invoice. It calls a [SpecStream](https://specstream.ai/x402) endpoint, gets `402 Payment Required`, signs a USDC payment on Base with [x402](https://docs.x402.org), sends the same request again and gets the answer.

This starter does that in Python and in TypeScript across all 18 SpecStream x402 endpoints: web search, page extraction, domain authority, backlinks, site intelligence, EU DORA sub-processors, sanctions screening, funded startups, commercial permits and more.

## The 18 endpoints

Read live from [`https://api.specstream.ai/.well-known/x402`](https://api.specstream.ai/.well-known/x402). Prices are per call in USDC, `exact` scheme, on Base (`eip155:8453`), with Arbitrum and Polygon offered too.

| Endpoint | Method | Price |
|---|---|---|
| `/v1/web-search` | GET | $0.007 ($0.002 with `speed=fast`) |
| `/v1/extract` | POST | $0.002 a page |
| `/v1/x402/authority` | POST | $0.002 |
| `/v1/x402/backlinks` | POST | $0.01 |
| `/v1/x402/anchors` | POST | $0.01 |
| `/v1/x402/site-intel` | POST | $0.025 |
| `/v1/data/dora/subprocessors` | GET | $0.05 |
| `/v1/x402/enrich-company` | POST | $0.05 |
| `/v1/x402/sanctions-screen` | POST | $0.05 |
| `/v1/x402/subprocessors` | POST | $0.05 |
| `/v1/x402/find-companies` | POST | $0.10 |
| `/v1/x402/companies-using` | POST | $0.10 |
| `/v1/x402/commercial-permits` | POST | $0.10 |
| `/v1/x402/funded-startups` | POST | $0.10 |
| `/v1/x402/fda-letters` | POST | $0.10 |
| `/v1/x402/trucking-carriers` | POST | $0.10 |
| `/v1/x402/public-tenders` | POST | $0.10 |
| `/v1/x402/global-sanctions` | POST | $0.10 |

All on `https://api.specstream.ai`. SpecStream search is first on WideSearch and scores 99 on SimpleQA Verified ([benchmarks](https://specstream.ai/benchmarks)).

## Discover and check every endpoint

Standard library only. Nothing is paid and nothing is signed: each endpoint gets one unpaid call and must answer 402 with an `exact` offer on Base at the manifest's price.

```bash
python3 discover_x402.py --verify
```

```
GET  https://api.specstream.ai/v1/web-search                       $0.007   402 ok
POST https://api.specstream.ai/v1/extract                          $0.002   402 ok
POST https://api.specstream.ai/v1/x402/authority                   $0.002   402 ok
POST https://api.specstream.ai/v1/x402/backlinks                   $0.01    402 ok
GET  https://api.specstream.ai/v1/data/dora/subprocessors          $0.05    402 ok
...
18 of 18 challenges verified
```

## Pay per call in Python

```bash
pip install eth-account
export X402_PRIVATE_KEY=0x...        # a wallet holding USDC on Base
python3 x402_client.py authority '{"domain": "stripe.com"}'
python3 x402_client.py web-search '{"q": "who founded Stripe"}'
python3 x402_client.py backlinks '{"target": "stripe.com", "mode": "domains", "direction": "inbound", "limit": 50}'
python3 x402_client.py authority --dry-run   # sign with a throwaway key, send nothing
```

Inside your own agent:

```python
from x402_client import pay_and_call

status, headers, body = pay_and_call(
    "POST", "https://api.specstream.ai/v1/x402/site-intel", {"domain": "stripe.com"}, private_key
)
```

## Pay per call in TypeScript

```bash
npm install
export X402_PRIVATE_KEY=0x...
npx tsx x402_client.ts authority '{"domain":"stripe.com"}'
npx tsx x402_client.ts web-search '{"q":"who founded Stripe"}'
```

```ts
import { payAndCall } from './x402_client.ts'

const res = await payAndCall('POST', 'https://api.specstream.ai/v1/x402/funded-startups', { state: 'CA', industry: 'Technology', limit: 25 }, privateKey)
console.log(await res.json())
```

## How a paid call works

1. The agent sends the request with no key. SpecStream answers `402` with a `PAYMENT-REQUIRED` header: base64 JSON listing the offers.
2. The client picks the `exact` offer on Base and signs an EIP-3009 `TransferWithAuthorization` for USDC (`0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913`) for exactly that amount to the offer's `payTo` address. Signing moves nothing.
3. The client sends the same request again with the x402 v2 payload in `PAYMENT-SIGNATURE`.
4. SpecStream settles the payment and answers, with a `PAYMENT-RESPONSE` header naming the transaction.

If the call fails on SpecStream's side after the payment settled, send the same request with the same `PAYMENT-SIGNATURE` again: it is answered and nothing is taken twice.

## Tests

```bash
python3 -m unittest -v test_x402_agent
X402_LIVE=1 python3 -m unittest -v test_x402_agent   # also reads the live manifest
```

12 tests cover manifest parsing, offer selection, the authorization window, the EIP-712 domain, the payment header and, with `eth-account` installed, a signature that recovers to the payer.

## Rather use a key?

The same data is on the REST API, the MCP server and the SDKs with an API key. Sign up at [specstream.ai](https://specstream.ai/x402) for $2 of credit with no card. Full reference: [specstream.ai/agents.md](https://specstream.ai/agents.md).

## Related data and plans

* Side by side: [SerpApi alternative](https://specstream.ai/alternatives/serpapi), [Exa alternative](https://specstream.ai/alternatives/exa), [Tavily alternative](https://specstream.ai/alternatives/tavily), [Firecrawl alternative](https://specstream.ai/alternatives/firecrawl)
* Open samples with DOIs: [SpecStream tools](https://zenodo.org/records/23904369) and [Open Web Authority 100K](https://zenodo.org/records/24798026)
* API reference, quickstarts and the MCP server: [specstream.ai/docs](https://specstream.ai/docs)
* Every request ready to run in Postman: [SpecStream API collection](https://www.postman.com/specstream-9463290/specstream/collection/b1o0cmn/specstream-api)
* Ready datasets searched in plain words: [dataset finder](https://specstream.ai/tools/dataset-finder)
* Current offers: [specstream.ai/deals](https://specstream.ai/deals)
* Monthly plans: Starter $49, Growth $199 and Scale $499, each fee paid back as API credit; Enterprise from $2,500 a month. Every new account starts with $2 of credit, no card: [specstream.ai/pricing](https://specstream.ai/pricing)

## License

MIT
