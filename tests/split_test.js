// Offline test: runs the real "Split into chunks" code from the workflow on the knowledge_base files.
// Usage: node tests/split_test.js
const fs = require('fs'), path = require('path');
const wf = JSON.parse(fs.readFileSync(path.join(__dirname, '../n8n/KB_Load_Documents_workflow.json'), 'utf8'));
const js = wf.nodes.find(n => n.name === 'Split into chunks').parameters.jsCode;
const dir = path.join(__dirname, '../knowledge_base');
const files = fs.readdirSync(dir).filter(f => f.endsWith('.md'));
const binary = Object.fromEntries(files.map((f, i) => [`Documents_${i}`, { fileName: f }]));
const helpers = { getBinaryDataBuffer: async (_, key) => fs.readFileSync(path.join(dir, binary[key].fileName)) };
const $input = { first: () => ({ binary }) };
const $ = () => ({ first: () => ({ json: { voyage_model: 'voyage-4' } }) });
(async () => {
  const out = (await new Function('$', '$input', `return (async function(){${js}}).call(this)`).call({ helpers }, $, $input))[0].json;
  for (const c of out.chunks) console.log(`${c.doc.padEnd(26)} ${c.section.padEnd(42)} ${c.content.split(/\s+/).length} words`);
  console.log(`${out.chunks.length} chunks from ${out.docs.length} documents`);
  const ok = out.chunks.length >= 20 && out.chunks.every(c => c.content.split(/\s+/).length < 400);
  console.log(ok ? 'PASS' : 'FAIL'); process.exit(ok ? 0 : 1);
})();
