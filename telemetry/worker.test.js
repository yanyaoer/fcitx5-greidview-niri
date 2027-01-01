import test from "node:test";
import assert from "node:assert/strict";
import {DatabaseSync} from "node:sqlite";
import {readFileSync} from "node:fs";
import {receive,archive} from "./worker.js";

function fixture() {
  const db = new DatabaseSync(":memory:");
  db.exec(readFileSync(new URL("./schema.sql",import.meta.url),"utf8"));
  return {db,REFRESH_TOKEN:"mock",FOLDER_ID:"mock",LIMIT:{limit:async()=>({success:true})},DB:{prepare(sql){
    const q=db.prepare(sql);
    return {args:[],bind(...args){this.args=args;return this},
      run(){return {meta:q.run(...this.args)}},all(){return {results:q.all(...this.args)}}};
  }}};
}
const valid={first:80,next4:10,later:5,cancel:5};
function post(env,data=valid,path="/v1/linux/r4") {
  const body=JSON.stringify(data);
  return receive(new Request("https://test.invalid"+path,{method:"POST",body,
    headers:{"content-type":"application/json","content-length":String(body.length)}}),env);
}
test("allow only counters, valid totals and fixed route",async()=>{
  const e=fixture();
  for (const bad of [null,{}, {...valid,word:"private"}, {...valid,first:10},
      {...valid,first:86,later:-1}, {...valid,next4:9.5,cancel:5.5},
      {...valid,first:"80"}, "x".repeat(140)]) assert.equal((await post(e,bad)).status,400);
  assert.equal((await post(e,valid,"/v1/linux/r4?x=1")).status,404);
  e.LIMIT.limit=()=>({success:false});
  assert.equal((await post(e)).status,429);
  assert.equal(e.db.prepare("SELECT * FROM totals").get(),undefined);
});
async function daily(n) {
  const e=fixture();
  for(let i=0;i<n;i++) assert.equal((await post(e)).status,204);
  await archive(e,()=>assert.fail("open day"));
  e.db.exec("UPDATE totals SET day=date('now','-1 day')");
  return e;
}
test("skip small groups and purge old rows",async()=>{
  const e=await daily(4);
  await archive(e,()=>assert.fail("small group"));
  e.db.exec("UPDATE totals SET day=date('now','-8 days')");
  await archive(e,()=>assert.fail());
  assert.equal(e.db.prepare("SELECT * FROM totals").get(),undefined);
});
test("daily upload has only aggregate fields and retries use the same id",async()=>{
  const e=await daily(5);
  let payload, calls=0, ids=0, match=false;
  async function fake(url,init) {
    assert.equal(init.redirect,"error");
    if(url.endsWith("/token"))return Response.json({access_token:"mock"});
    if(url.includes("generateIds")){ids++;return Response.json({ids:["fixed"]})}
    if(url.includes("alt=media"))return new Response(match?payload:"wrong");
    assert.ok(url.includes("uploadType=multipart"));
    const bodies=init.body.split("\r\n").filter(x=>x.startsWith("{")).map(x=>JSON.parse(x));
    assert.equal(bodies[0].id,"fixed");
    assert.deepEqual(bodies[1],{day:bodies[1].day,algorithm:"linux-r4",batches:5,first:400,next4:50,later:25,cancel:25});
    payload=JSON.stringify(bodies[1]);
    return new Response(null,{status:++calls===1?503:409});
  }
  await assert.rejects(archive(e,fake));
  await assert.rejects(archive(e,fake));
  match=true;
  await archive(e,fake);
  assert.equal(ids,1);
  assert.equal(e.db.prepare("SELECT * FROM totals").get(),undefined);
});
test("successful upload clears only closed day",async()=>{
  const e=await daily(6);
  await post(e);
  await archive(e,async url=>Response.json(url.endsWith("/token")?{access_token:"mock"}:
    url.includes("generateIds")?{ids:["a"]}:{id:"a"}));
  assert.equal(e.db.prepare("SELECT sum(batches) n FROM totals").get().n,1);
});

test("daily cap rejects excess reports without touching counters",async()=>{
  const e=fixture();
  assert.equal((await post(e)).status,204);
  e.db.exec("UPDATE totals SET batches=499");
  assert.equal((await post(e)).status,204);
  assert.equal((await post(e)).status,429);
  const row=e.db.prepare("SELECT * FROM totals").get();
  assert.equal(row.batches,500);
  assert.equal(row.first,160);
});
test("unconfigured Drive keeps closed aggregates without a network call",async()=>{
  const e=await daily(5);
  delete e.REFRESH_TOKEN;
  await archive(e,()=>assert.fail());
  assert.equal(e.db.prepare("SELECT batches FROM totals").get().batches,5);
});

test("macOS requires a separate database and never contributes to Linux totals",async()=>{
  const linux=fixture(), mac=fixture();
  assert.equal((await post(linux,valid,"/v1/mac/r4")).status,404);
  linux.MAC_DB=mac.DB;
  assert.equal((await post(linux,valid,"/v1/mac/r4")).status,204);
  assert.equal(linux.db.prepare("SELECT * FROM totals").get(),undefined);
  assert.equal(mac.db.prepare("SELECT batches FROM totals").get().batches,1);
  mac.db.exec("UPDATE totals SET day=date('now','-1 day'), batches=5");
  let archived=false;
  await archive(linux,async (url,opts)=>{
    if(url.endsWith("/token")) return Response.json({access_token:"mock"});
    if(url.includes("generateIds")) return Response.json({ids:["macfile"]});
    assert.match(opts.body,/"algorithm":"mac-r4"/);
    assert.match(opts.body,/hl-mac-r4-/);
    archived=true;
    return Response.json({id:"macfile"});
  });
  assert.ok(archived);
});
