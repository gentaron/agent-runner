# Workload identity / Federation A and B

This is an OIDC verifier, not SPIFFE/SPIRE and not a certificate authority.
GitHub signs short-lived Actions tokens. The Worker validates the signature against GitHub's fixed JWKS endpoint, issuer, audience, time bounds, immutable owner/repository IDs, repository name, default branch and dedicated manually dispatched workflow. No trust between groups is granted; identity is not authorization. No production app or API is modified.

## Membership
A: QAIZ, infocollect, CELINT, Mathematical-Physics-Lab-, orbital-eternity. Undercurrent is pending verification (deny by default). QAIG does not exist and is excluded.
B: edu, edutext, image, edunft, genesisvault.
The registry is private source code. Do not copy this list into public repositories.

## Deploy only on Workers Free
1. Confirm the Cloudflare account is on Workers Free, with no paid add-ons. Do not upgrade or buy infrastructure.
2. In Workers & Pages create a Worker named workload-identity-gateway, use the module editor, replace the default module with worker.mjs, and deploy. No KV, D1, secrets, or external packages are required. Alternatively, from this directory run an already-installed Wrangler with `wrangler deploy` after authenticating to the correct free account.
3. Verify GET /health on the actual Worker HTTPS URL. Never enable request logging of Authorization headers.
4. In each registered repository configure the Actions repository variable IDENTITY_GATEWAY_URL to the verified HTTPS Worker origin (no trailing slash). Install identity-proof.yml in .github/workflows/ on the registered default branch. Workflow is manual-only; do not schedule or auto-run. Run only after checking remaining included Actions minutes and a zero overage budget for private repositories.
5. From Actions select Identity proof and manually dispatch on the default branch. Expected output: group and repository, never the JWT. Each repo gets a distinct identity.
6. Treat a verified identity as identity only. For any future API, implement a separate explicit per-operation policy, deny by default, and validate at the actual resource server. Never trust client-provided group headers or this gateway's unsigned JSON as a portable credential.
7. To revoke, remove the repository ID from the Worker registry and redeploy. A branch rename requires reviewing and updating the registry. Do not add unverified repos by name alone.
8. To roll back, disable/delete this new Worker and remove optional manual workflows/variables. Existing services remain unaffected.

Tokens are short-lived bearer tokens and can be replayed during their validity. This endpoint has no privileged side effects and issues no new token. It does not authenticate deployed Netlify/Vercel/Cloudflare workloads, or identify different agents sharing one workflow. A separate runtime attestation and authorization system is necessary for that. No cross-domain federation or mTLS is implemented. No paid services required; GitHub private Actions use included quota, and the Worker is subject to Free plan limits.

Local tests: `node --test worker.test.mjs` (Node 22+). Deployment and real GitHub tokens must still be tested.
