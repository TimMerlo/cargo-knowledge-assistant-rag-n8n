// Asks every test question through the real chat webhook and scores the answers.
// Usage: node tests/eval.js <chat-url>   e.g. http://localhost:5678/webhook/<webhookId>/chat
// Waits between questions so a Voyage AI free account (low rate limit) is not exceeded.
const fs = require('fs'), path = require('path');
const url = process.argv[2], wait = +(process.argv[3] || 21000);
const qs = JSON.parse(fs.readFileSync(path.join(__dirname, 'questions.json'), 'utf8'));
const sleep = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  let pass = 0; const rows = [];
  for (const [i, t] of qs.entries()) {
    const t0 = Date.now();
    const r = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action: 'sendMessage', sessionId: 'eval-' + Date.now(), chatInput: t.q }) });
    const out = ((await r.json()) || {}).output || '';
    const secs = ((Date.now() - t0) / 1000).toFixed(1);
    const notFound = /could not find this in the handbook/i.test(out);
    const ok = t.doc === null ? notFound
      : !notFound && out.includes(t.doc) && t.must.every(m => out.toLowerCase().includes(m.toLowerCase()));
    if (ok) pass++;
    rows.push({ n: i + 1, ok, secs, q: t.q });
    console.log(`${ok ? 'PASS' : 'FAIL'} ${i + 1}. ${t.q} (${secs}s)\n     ${out.replace(/\n+/g, ' | ').slice(0, 400)}`);
    if (i < qs.length - 1) await sleep(wait);
  }
  console.log(`\n${pass}/${qs.length} passed`);
})();
