// Pay SpecStream per call in USDC with x402: no sign up, no API key.
//
//   npm install
//   export X402_PRIVATE_KEY=0x...   # a wallet holding USDC on Base
//   npx tsx x402_client.ts authority '{"domain":"stripe.com"}'
//   npx tsx x402_client.ts web-search '{"q":"who founded Stripe"}'
//   npx tsx x402_client.ts authority --dry-run
//
// 1. Send the request with no key: the server answers 402 with a PAYMENT-REQUIRED header.
// 2. Pick the exact offer on Base (eip155:8453) and sign an EIP-3009 TransferWithAuthorization.
// 3. Send the same request again with the payment in PAYMENT-SIGNATURE.
// 4. The answer carries a PAYMENT-RESPONSE header naming the settle transaction.

import { randomBytes } from 'node:crypto'
import { privateKeyToAccount, generatePrivateKey } from 'viem/accounts'
import type { Hex } from 'viem'

const MANIFEST_URL = 'https://api.specstream.ai/.well-known/x402'
const BASE = 'eip155:8453'

type Offer = { scheme: string; network: string; asset: Hex; amount: string; payTo: Hex; maxTimeoutSeconds: number; extra?: { name?: string; version?: string } }
type Challenge = { x402Version: number; resource: unknown; accepts: Offer[]; extensions?: unknown }
type Resource = { url: string; method: 'GET' | 'POST'; accepts: Offer[]; extensions?: { bazaar?: { info?: { input?: { body?: object; queryParams?: object } } } } }

const b64 = (o: unknown) => Buffer.from(JSON.stringify(o)).toString('base64')
const unb64 = <T>(s: string): T => JSON.parse(Buffer.from(s, 'base64').toString('utf8'))

export function pickOffer(accepts: Offer[], network = BASE): Offer | undefined {
    return accepts.find((o) => o.scheme === 'exact' && o.network === network)
}

export async function endpoints() {
    const manifest = (await (await fetch(MANIFEST_URL)).json()) as { resources: Resource[] }
    return manifest.resources.map((r) => {
        const input = r.extensions?.bazaar?.info?.input ?? {}
        return { name: r.url.split('/').pop()!, method: r.method, url: r.url, priceUsd: Number(pickOffer(r.accepts)?.amount ?? 0) / 1e6, example: input.body ?? input.queryParams ?? {} }
    })
}

function send(method: string, url: string, body: object, headers: Record<string, string> = {}) {
    if (method === 'GET') return fetch(`${url}?${new URLSearchParams(body as Record<string, string>)}`, { headers })
    return fetch(url, { method, headers: { 'Content-Type': 'application/json', ...headers }, body: JSON.stringify(body) })
}

export async function payAndCall(method: string, url: string, body: object, privateKey: Hex, dryRun = false) {
    const first = await send(method, url, body)
    if (first.status !== 402) return first
    const challenge = unb64<Challenge>(first.headers.get('PAYMENT-REQUIRED')!)
    const offer = pickOffer(challenge.accepts)
    if (!offer) throw new Error('No exact offer on Base in this challenge.')

    const account = privateKeyToAccount(privateKey)
    const now = Math.floor(Date.now() / 1000)
    const authorization = {
        from: account.address,
        to: offer.payTo,
        value: offer.amount,
        validAfter: String(now - 600),
        validBefore: String(now + offer.maxTimeoutSeconds),
        nonce: `0x${randomBytes(32).toString('hex')}` as Hex,
    }
    const signature = await account.signTypedData({
        domain: { name: offer.extra?.name ?? 'USD Coin', version: offer.extra?.version ?? '2', chainId: Number(offer.network.split(':')[1]), verifyingContract: offer.asset },
        types: {
            TransferWithAuthorization: [
                { name: 'from', type: 'address' },
                { name: 'to', type: 'address' },
                { name: 'value', type: 'uint256' },
                { name: 'validAfter', type: 'uint256' },
                { name: 'validBefore', type: 'uint256' },
                { name: 'nonce', type: 'bytes32' },
            ],
        },
        primaryType: 'TransferWithAuthorization',
        message: { ...authorization, value: BigInt(authorization.value), validAfter: BigInt(authorization.validAfter), validBefore: BigInt(authorization.validBefore) },
    })
    const payment = b64({ x402Version: challenge.x402Version, resource: challenge.resource, accepted: offer, payload: { signature, authorization }, ...(challenge.extensions ? { extensions: challenge.extensions } : {}) })
    if (dryRun) return new Response(JSON.stringify({ would_pay_usd: Number(offer.amount) / 1e6, authorization }), { status: 200 })
    return send(method, url, body, { 'PAYMENT-SIGNATURE': payment })
}

async function main(argv: string[]) {
    const dryRun = argv.includes('--dry-run')
    const args = argv.filter((a) => a !== '--dry-run')
    const row = (await endpoints()).find((e) => e.name === args[0] || e.url === args[0])
    if (!row) throw new Error(`Unknown endpoint ${args[0]}. Run: python3 discover_x402.py`)
    const body = args[1] ? JSON.parse(args[1]) : row.example
    let key = process.env.X402_PRIVATE_KEY as Hex | undefined
    if (!key && !dryRun) throw new Error('Set X402_PRIVATE_KEY to a wallet holding USDC on Base, or pass --dry-run.')
    key ??= generatePrivateKey()
    const res = await payAndCall(row.method, row.url, body, key, dryRun)
    const receipt = res.headers.get('PAYMENT-RESPONSE')
    if (receipt) console.error('settled:', JSON.stringify(unb64(receipt)))
    console.log(await res.text())
    process.exitCode = res.ok ? 0 : 1
}

if (process.argv[1]?.endsWith('x402_client.ts')) main(process.argv.slice(2))
