import test from "node:test";
import assert from "node:assert/strict";
import worker,{verify,AUDIENCE} from "./worker.mjs";
const {privateKey,publicKey}=await crypto.subtle.generateKey({name:"RSASSA-PKCS1-v1_5",modulusLength:2048,publicExponent:new Uint8Array([1,0,1]),hash:"SHA-256"},true,["sign","verify"]);
const jwk=await crypto.subtle.exportKey("jwk",publicKey);
const keys=async()=>[{...jwk,kid:"test",alg:"RS256",use:"sig"}];
const now=1800000000;
const claims={iss:"https://token.actions.githubusercontent.com",aud:AUDIENCE,iat:now-5,nbf:now-5,exp:now+300,jti:"test",repository_owner_id:"68892208",repository_id:"1215812938",repository:"gentaron/edu",ref:"refs/heads/main",workflow_ref:"gentaron/edu/.github/workflows/identity-proof.yml@refs/heads/main",event_name:"workflow_dispatch"};
const b64=x=>Buffer.from(x).toString("base64url");
async function sign(c=claims,h={alg:"RS256",kid:"test"}){
 const input=b64(JSON.stringify(h))+"."+b64(JSON.stringify(c));
 const sig=await crypto.subtle.sign("RSASSA-PKCS1-v1_5",privateKey,new TextEncoder().encode(input));
 return input+"."+b64(sig);
}
test("group B",async()=>assert.equal((await verify(await sign(),keys,now)).federation,"B"));
test("group A",async()=>assert.equal((await verify(await sign({...claims,repository_id:"1013245642",repository:"gentaron/orbital-eternity",workflow_ref:"gentaron/orbital-eternity/.github/workflows/identity-proof.yml@refs/heads/main"}),keys,now)).federation,"A"));
test("Undercurrent uses its immutable repository identity and Federation A label", async () => {
  const branch = "refs/heads/claude/seo-keyword-search-site-lbznbv";
  const make = { ...claims, repository_id: "1361115667", repository: "gentaron/seo", ref: branch,
    workflow_ref: "gentaron/seo/.github/workflows/identity-proof.yml@" + branch };
  const checked = await verify(await sign(make), keys, now);
  assert.equal(checked.identity, "urn:gentaron:workload:a:seo");
  assert.equal(checked.federation, "A");
  await assert.rejects(verify(await sign({ ...make, repository: "gentaron/undercurrent" }), keys, now));
});
for(const [label,change] of Object.entries({issuer:{iss:"https://evil.invalid"},audience:{aud:"other"},expired:{exp:now-1},future:{nbf:now+60},lifetime:{exp:now+9999},owner:{repository_owner_id:"99"},repo:{repository_id:"99"},spoof:{repository:"gentaron/QAIZ"},branch:{ref:"refs/heads/dev"},event:{event_name:"pull_request_target"},workflow:{workflow_ref:"other"},reusable:{job_workflow_ref:"other"}})){
 test("reject "+label,async()=>assert.rejects(verify(await sign({...claims,...change}),keys,now)));
}
test("reject forged signature",async()=>{const [h,p,s]=(await sign()).split(".");const payload=b64(JSON.stringify({...claims,jti:"forged"}));await assert.rejects(verify([h,payload,s].join("."),keys,now));});
test("reject none algorithm",async()=>assert.rejects(verify(await sign(claims,{alg:"none",kid:"test"}),keys,now)));
test("health and anonymous rejection",async()=>{assert.equal((await worker.fetch(new Request("https://example.test/health"))).status,200);assert.equal((await worker.fetch(new Request("https://example.test/v1/identity",{method:"POST"}))).status,401);});
