// GitHub Actions OIDC identity gateway. No persistent credentials or data.
const ISSUER = "https://token.actions.githubusercontent.com";
export const AUDIENCE = "urn:gentaron:workload-identity:v1";
const OWNER_ID = "68892208";
const REGISTRY = Object.freeze({
  "1322756471": ["A", "QAIZ", "claude/quant-ai-cloudflare-deploy-956zyw"],
  "1355086939": ["A", "infocollect", "claude/github-ai-tools-pwa-77pbbx"],
  "1481765306": ["A", "CELINT", "ccr-63691940-hzv7wk"],
  "1415438626": ["A", "Mathematical-Physics-Lab-", "main"],
  "1013245642": ["A", "orbital-eternity", "main"],
  "1215812938": ["B", "edu", "main"],
  "1216130413": ["B", "edutext", "main"],
  "1216084672": ["B", "image", "main"],
  "1217016161": ["B", "edunft", "main"],
  "1155194653": ["B", "genesisvault", "main"]
});
// Undercurrent is not registered until its immutable repository ID is verified.
const decoder = new TextDecoder("utf-8", { fatal: true });
const encoder = new TextEncoder();
function b64(s) {
  if (!/^[A-Za-z0-9_-]+$/.test(s) || s.length % 4 === 1) throw Error("invalid encoding");
  return Uint8Array.from(atob(s.replace(/-/g, "+").replace(/_/g, "/")), c => c.charCodeAt(0));
}
function parse(s) { return JSON.parse(decoder.decode(b64(s))); }
let keyCache, cacheExpiry = 0, pending;
async function githubKeys() {
  if (keyCache && Date.now() < cacheExpiry) return keyCache;
  if (!pending) pending = (async () => {
    const res = await fetch(ISSUER + "/.well-known/jwks", { redirect: "error", signal: AbortSignal.timeout(5000) });
    if (!res.ok) throw Error("issuer unavailable");
    const data = await res.json();
    if (!Array.isArray(data.keys) || !data.keys.length) throw Error("issuer unavailable");
    keyCache = data.keys;
    cacheExpiry = Date.now() + 300000;
    return keyCache;
  })().finally(() => { pending = undefined; });
  return pending;
}
export async function verify(token, keys = githubKeys, now = Math.floor(Date.now()/1000)) {
  if (typeof token !== "string" || token.length > 16384) throw Error("invalid token");
  const parts = token.split(".");
  if (parts.length !== 3) throw Error("invalid token");
  const [h, p, s] = parts;
  const header = parse(h);
  if (header.alg !== "RS256" || typeof header.kid !== "string" || !header.kid || header.crit !== undefined) throw Error("invalid header");
  const c = parse(p);
  const key = (await keys()).find(k => k.kid === header.kid && k.kty === "RSA" && (!k.use || k.use === "sig") && (!k.alg || k.alg === "RS256"));
  if (!key) throw Error("unknown key");
  const imported = await crypto.subtle.importKey("jwk", key, {name:"RSASSA-PKCS1-v1_5",hash:"SHA-256"}, false, ["verify"]);
  if (!await crypto.subtle.verify("RSASSA-PKCS1-v1_5", imported, b64(s), encoder.encode(h+"."+p))) throw Error("invalid signature");
  if (c.iss !== ISSUER || c.aud !== AUDIENCE || ![c.exp,c.iat,c.nbf].every(Number.isSafeInteger)
    || c.exp <= now || c.nbf > now+30 || c.iat > now+30 || c.exp <= c.iat || c.exp-c.iat > 900
    || c.nbf > c.exp || typeof c.jti !== "string" || !c.jti) throw Error("invalid claims");
  if (c.repository_owner_id !== OWNER_ID || typeof c.repository_id !== "string" || !Object.hasOwn(REGISTRY,c.repository_id)) throw Error("unregistered");
  const [group, repo, branch] = REGISTRY[c.repository_id];
  const full = "gentaron/"+repo;
  const ref = "refs/heads/"+branch;
  const workflow = full+"/.github/workflows/identity-proof.yml@"+ref;
  if (c.repository !== full || c.ref !== ref || c.workflow_ref !== workflow || c.event_name !== "workflow_dispatch"
    || (c.job_workflow_ref !== undefined && c.job_workflow_ref !== workflow)) throw Error("untrusted workflow");
  return { federation: group, identity: "urn:gentaron:workload:"+group.toLowerCase()+":"+repo.toLowerCase(), repository: full, expires_at: c.exp };
}
function reply(data, status = 200) {
  return Response.json(data,{status,headers:{"Cache-Control":"no-store","X-Content-Type-Options":"nosniff"}});
}
export default { async fetch(request) {
  const url = new URL(request.url);
  if (request.method === "GET" && url.pathname === "/health") return reply({status:"ok"});
  if (request.method !== "POST" || url.pathname !== "/v1/identity") return reply({error:"not_found"},404);
  const auth = request.headers.get("Authorization") || "";
  if (!auth.startsWith("Bearer ")) return reply({error:"unauthorized"},401);
  try { return reply(await verify(auth.slice(7))); }
  catch { return reply({error:"unauthorized"},401); }
}};
