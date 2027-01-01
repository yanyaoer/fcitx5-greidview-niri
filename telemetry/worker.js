// Fixed 100-event batches. Never persist a request, header, timestamp or identifier.
const fields = ["first", "next4", "later", "cancel"];
const reply = status => new Response(null, {status});
export async function receive(req, env) {
  const url = new URL(req.url);
  const db = url.pathname === "/v1/linux/r4" ? env.DB :
    url.pathname === "/v1/mac/r4" ? env.MAC_DB : null;
  if (req.method !== "POST" || !db || url.search)
    return reply(404);
  const size = Number(req.headers.get("content-length"));
  if (!Number.isInteger(size) || size < 1 || size > 128 ||
      req.headers.get("content-type") !== "application/json" ||
      req.headers.has("content-encoding")) return reply(400);
  if (!(await env.LIMIT.limit({key:"linux-r4"})).success) return reply(429);
  const body = await req.json().catch(() => null);
  if (!body || Object.keys(body).length !== fields.length) return reply(400);
  const values = fields.map(k => body[k]);
  if (!values.every(n => Number.isInteger(n) && n >= 0 && n <= 100) ||
      values.reduce((a,b) => a+b,0) !== 100) return reply(400);
  const result = await db.prepare(`INSERT INTO totals(day,batches,first,next4,later,cancel)
    VALUES(date('now'),1,?,?,?,?) ON CONFLICT(day) DO UPDATE SET
    batches=batches+1,first=first+excluded.first,next4=next4+excluded.next4,
    later=later+excluded.later,cancel=cancel+excluded.cancel WHERE batches < 500`).bind(...values).run();
  return reply(result.meta.changes ? 204 : 429);
}
const drive = "https://www.googleapis.com/drive/v3/files";
async function checked(res) {
  if (!res.ok) throw Error("archive unavailable");
  return res.json();
}
export async function archive(env, send=fetch) {
  await exportDaily(env, env.DB, "linux-r4", send);
  if (env.MAC_DB) await exportDaily(env, env.MAC_DB, "mac-r4", send);
}
async function exportDaily(env, db, algorithm, send) {
  await db.prepare("DELETE FROM totals WHERE day < date('now','-7 days')").run();
  const {results} = await db.prepare(
    "SELECT * FROM totals WHERE day < date('now') AND batches >= 5 ORDER BY day LIMIT 2"
  ).all();
  if (!results.length || !env.REFRESH_TOKEN || !env.FOLDER_ID) return;
  const token = await checked(await send("https://oauth2.googleapis.com/token", {
    method:"POST",redirect:"error",body:new URLSearchParams({
      client_id:env.CLIENT_ID, client_secret:env.CLIENT_SECRET,
      refresh_token:env.REFRESH_TOKEN, grant_type:"refresh_token"
    })
  }));
  if (!token.access_token) throw Error("authorization unavailable");
  const headers = {Authorization:"Bearer "+token.access_token};
  for (const row of results) {
    let id = row.file_id;
    if (!id) {
      const ids = await checked(await send(drive+"/generateIds?count=1&space=drive",{headers,redirect:"error"}));
      id = ids.ids[0];
      if (!/^[\w-]+$/.test(id)) throw Error("invalid file id");
      const lock = await db.prepare("UPDATE totals SET file_id=? WHERE day=? AND file_id IS NULL")
        .bind(id,row.day).run();
      if (!lock.meta.changes) continue;
    }
    const meta = {id,name:"hl-"+algorithm+"-"+row.day+".json",mimeType:"application/json"};
    if (env.FOLDER_ID) meta.parents = [env.FOLDER_ID];
    const {day,batches,first,next4,later,cancel} = row;
    const data = JSON.stringify({day,algorithm,batches,first,next4,later,cancel});
    const body = [JSON.stringify(meta),data].map(x =>
      "--hlbatch\r\nContent-Type: application/json\r\n\r\n"+x+"\r\n").join("")+"--hlbatch--\r\n";
    const res = await send("https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart", {
      method:"POST",headers:{...headers,"Content-Type":"multipart/related; boundary=hlbatch"},
      redirect:"error",body
    });
    // Reuse the reserved id if a previous upload succeeded but cleanup failed.
    if (res.status === 409) {
      const existing = await send(drive+"/"+id+"?alt=media",{headers,redirect:"error"});
      if (!existing.ok || await existing.text() !== data) throw Error("archive conflict");
    } else if ((await checked(res)).id !== id) throw Error("incomplete archive");
    await db.prepare("DELETE FROM totals WHERE day=? AND file_id=?").bind(day,id).run();
  }
}
export default {
  async fetch(req,env) {
    try { return await receive(req,env); } catch { return reply(503); }
  },
  async scheduled(_event,env) { await archive(env); }
};
