# Generates the two n8n workflows of the Cargo Knowledge Assistant (ASCII-only JSON):
#   n8n/KB_Load_Documents_workflow.json  - upload handbook files -> chunks -> Voyage AI vectors -> Supabase
#   n8n/KB_Assistant_workflow.json       - chat question -> vector search -> Claude answers with sources
import json, uuid, pathlib
here = pathlib.Path(__file__).parent

SPLIT = r'''
// Step 1: split each uploaded Markdown file into chunks, one per "## " section.
// Each chunk starts with the document title and section heading, so it makes sense on its own.
const item = $input.first();
const chunks = [], docs = [];
for (const key of Object.keys(item.binary || {})) {
  const bin = item.binary[key];
  const name = bin.fileName || key;
  if (!/\.(md|txt)$/i.test(name)) continue;
  const text = (await this.helpers.getBinaryDataBuffer(0, key)).toString('utf8').replace(/\r\n/g, '\n');
  const title = ((text.match(/^#\s+(.+)$/m) || [])[1] || name).trim();
  docs.push(name);
  const parts = text.split(/^##\s+/m).slice(1);
  if (!parts.length) parts.push('General\n' + text.replace(/^#\s+.+$/m, ''));
  for (const part of parts) {
    const [heading, ...body] = part.split('\n');
    const content = body.join('\n').trim();
    if (!content) continue;
    chunks.push({ doc: name, section: heading.trim(), content: `${title} - ${heading.trim()}\n${content}` });
  }
}
if (!chunks.length) throw new Error('No .md or .txt file with text was uploaded.');
return [{ json: { docs, chunks } }];
'''

ROWS = r'''
// Step 2: attach each vector to its chunk (Voyage returns them with an index).
const { docs, chunks } = $('Split into chunks').first().json;
const data = $input.first().json.data || [];
if (data.length !== chunks.length) throw new Error(`Voyage AI returned ${data.length} vectors for ${chunks.length} chunks.`);
const rows = chunks.map((c, i) => ({ ...c, embedding: data.find(d => d.index === i).embedding }));
const tokens = ($input.first().json.usage || {}).total_tokens || 0;
const inList = docs.map(d => '"' + d.replace(/"/g, '') + '"').join(',');
return [{ json: { rows, docs, tokens, delete_filter: `doc=in.(${encodeURIComponent(inList)})`,
  summary: `Loaded ${rows.length} chunks from ${docs.length} document(s): ${docs.join(', ')}. Voyage AI used ${tokens} tokens.` } }];
'''

PREP_QUERY = r'''
// Step 1: turn the question into a vector with Voyage AI (input_type "query").
const q = String($('Chat').first().json.chatInput || '').trim();
const cfg = $('Config (edit me)').first().json;
return [{ json: { question: q, voyage_body: { model: cfg.voyage_model, input_type: 'query', input: [q || '?'] } } }];
'''

BUILD_PROMPT = r'''
// Step 2: keep the chunks that are close enough in meaning and give them to Claude as numbered sources.
const cfg = $('Config (edit me)').first().json;
const question = $('Prepare question').first().json.question;
const matches = $input.all().map(i => i.json).filter(m => m && m.content);
const minSim = Number(cfg.min_similarity) || 0.3;
const sources = matches.filter(m => m.similarity >= minSim).slice(0, 5);
const top = matches.length ? Math.max(...matches.map(m => m.similarity)) : 0;
const context = sources.map((s, i) => `[${i + 1}] (${s.doc} - ${s.section})\n${s.content}`).join('\n\n');
const system =
  'You are the internal assistant of the Cargo & Parts Shipping team. Answer ONLY from the numbered handbook sources given to you.\n' +
  '- Cite the sources you used like [1] or [2][3] right after the sentence.\n' +
  '- If the sources do not contain the answer, reply exactly: "I could not find this in the handbook." and suggest who to ask if a source names a contact.\n' +
  '- Do not use outside knowledge, do not guess numbers, dates or rules.\n' +
  '- Be short: at most 5 sentences or a short list. Answer in the language of the question.';
const user = sources.length ? `HANDBOOK SOURCES:\n${context}\n\nQUESTION: ${question}` : `HANDBOOK SOURCES: (none found)\n\nQUESTION: ${question}`;
return [{ json: { question, sources, top_similarity: top,
  llm_body: { model: cfg.claude_model, max_tokens: 4000, system, messages: [{ role: 'user', content: user }] } } }];
'''

FORMAT = r'''
// Step 3: build the chat reply (answer + list of sources actually cited) and the log record.
const p = $('Build prompt').first().json;
const resp = $input.first().json;
const block = (resp.content || []).find(b => b.type === 'text');
let answer = block ? block.text.trim() : '';
if (!answer) answer = 'Sorry, the assistant is not available right now. Please try again or check the handbook folder.';
const notFound = /could not find this in the handbook/i.test(answer) || !p.sources.length;
const cited = [...new Set([...answer.matchAll(/\[(\d+)\]/g)].map(m => +m[1]))].filter(n => n >= 1 && n <= p.sources.length).sort((x, y) => x - y);
const used = cited.map(n => ({ n, doc: p.sources[n - 1].doc, section: p.sources[n - 1].section, similarity: +p.sources[n - 1].similarity.toFixed(3) }));
const output = used.length ? `${answer}\n\n**Sources:**\n${used.map(u => `- [${u.n}] ${u.doc} - ${u.section}`).join('\n')}` : answer;
const record = { session_id: $('Chat').first().json.sessionId || null, question: p.question, answer, found_in_docs: !notFound,
  top_similarity: +p.top_similarity.toFixed(3), sources: used };
return [{ json: { output, record } }];
'''

def nid(): return str(uuid.uuid4())
def node(name, typ, ver, params, **extra): return {'parameters': params, 'id': nid(), 'name': name, 'type': typ, 'typeVersion': ver, 'position': [0, 0], **extra}
def code(name, js): return node(name, 'n8n-nodes-base.code', 2, {'jsCode': js.strip()})
def http(name, url, cred, body=None, method='POST', headers=None, cred_type='predefinedCredentialType'):
    p = {'method': method, 'url': url, 'options': {}}
    if cred_type == 'predefinedCredentialType': p.update(authentication='predefinedCredentialType', nodeCredentialType=cred)
    else: p.update(authentication='genericCredentialType', genericAuthType=cred)
    if headers: p.update(sendHeaders=True, headerParameters={'parameters': [{'name': k, 'value': v} for k, v in headers]})
    if body: p.update(sendBody=True, specifyBody='json', jsonBody=body)
    return node(name, 'n8n-nodes-base.httpRequest', 4.2, p, retryOnFail=True, maxTries=3, waitBetweenTries=3000)
def config(extra):
    return node('Config (edit me)', 'n8n-nodes-base.set', 3.4, {'assignments': {'assignments':
        [{'id': nid(), 'name': 'supabase_url', 'value': 'https://YOUR-PROJECT-REF.supabase.co', 'type': 'string'},
         {'id': nid(), 'name': 'voyage_model', 'value': 'voyage-4', 'type': 'string'}] + extra}, 'options': {}})
SB = "={{ $('Config (edit me)').first().json.supabase_url }}"
def chain(nodes, cols=4):
    for k, n in enumerate(nodes): n['position'] = [(k % cols) * 260, (k // cols) * 220]   # rows of four: readable on narrow screens
    names = [n['name'] for n in nodes]
    return {a: {'main': [[{'node': b, 'type': 'main', 'index': 0}]]} for a, b in zip(names, names[1:])}
def save(name, wid, nodes, fname):
    wf = {'name': name, 'id': wid, 'nodes': nodes, 'connections': chain(nodes), 'settings': {'executionOrder': 'v1'}, 'active': False}
    (here / fname).write_text(json.dumps(wf, indent=2, ensure_ascii=True)); print('written', fname, len(nodes), 'nodes')

# --- workflow 1: load documents ---
load = [
 node('Upload documents', 'n8n-nodes-base.formTrigger', 2.3, {'formTitle': 'Load handbook documents',
   'formDescription': 'Upload Markdown (.md) or text files. Each file is split into sections, turned into vectors with Voyage AI and saved in Supabase. Uploading a file again replaces its old version.',
   'formFields': {'values': [{'fieldLabel': 'Documents', 'fieldType': 'file', 'acceptFileTypes': '.md,.txt', 'multipleFiles': True, 'requiredField': True}]},
   'options': {'path': 'kb-upload', 'appendAttribution': False, 'buttonLabel': 'Load documents'}}, webhookId='5b2e8c1d-7f43-4a9e-b0d6-2c81e4f9a307'),
 code('Split into chunks', SPLIT),     # before Config: a Set node does not pass the uploaded files on
 config([]),
 http('Voyage AI (document vectors)', 'https://api.voyageai.com/v1/embeddings', 'httpHeaderAuth', cred_type='generic',
      body="={{ JSON.stringify({ model: $json.voyage_model, input_type: 'document', input: $('Split into chunks').first().json.chunks.map(c => c.content) }) }}"),
 code('Match vectors to chunks', ROWS),
 http('Delete old versions', SB + "/rest/v1/kb_chunks?{{ $json.delete_filter }}", 'supabaseApi', method='DELETE'),
 http('Save chunks to Supabase', SB + '/rest/v1/kb_chunks', 'supabaseApi', body="={{ JSON.stringify($('Match vectors to chunks').first().json.rows) }}", headers=[('Prefer', 'return=minimal')]),
 node('Done', 'n8n-nodes-base.form', 2.3, {'operation': 'completion', 'respondWith': 'text', 'completionTitle': 'Documents loaded',
   'completionMessage': "={{ $('Match vectors to chunks').first().json.summary }}", 'options': {}}, webhookId='a4c7d2e9-1b68-4f35-9e0a-7d3f5b2c8e16'),
]
save('Cargo KB - Load documents', 'CargoKBLoad00001', load, 'KB_Load_Documents_workflow.json')

# --- workflow 2: assistant ---
ask = [
 node('Chat', '@n8n/n8n-nodes-langchain.chatTrigger', 1.5, {'public': True, 'mode': 'hostedChat',
   'initialMessages': 'Hi! Ask me about export documents, dangerous goods, customs, booking or packaging. I answer only from the team handbook and show my sources.',
   'options': {'responseMode': 'lastNode', 'title': 'Cargo handbook assistant', 'subtitle': 'Answers from the team handbook, with sources (demo data)', 'inputPlaceholder': 'Ask a question...'}},
   webhookId='c3f9a1e7-5d24-4b8c-a6e0-9b17d2f4c853'),
 config([{'id': nid(), 'name': 'claude_model', 'value': 'claude-haiku-5-5', 'type': 'string'},
         {'id': nid(), 'name': 'min_similarity', 'value': 0.3, 'type': 'number'}]),
 code('Prepare question', PREP_QUERY),
 http('Voyage AI (question vector)', 'https://api.voyageai.com/v1/embeddings', 'httpHeaderAuth', body='={{ JSON.stringify($json.voyage_body) }}', cred_type='generic'),
 http('Search Supabase', SB + '/rest/v1/rpc/match_kb_chunks', 'supabaseApi',
      body="={{ JSON.stringify({ query_embedding: $json.data[0].embedding, match_count: 6 }) }}"),
 code('Build prompt', BUILD_PROMPT),
 http('Ask Claude', 'https://api.anthropic.com/v1/messages', 'anthropicApi', body='={{ JSON.stringify($json.llm_body) }}', headers=[('anthropic-version', '2023-06-01')]),
 code('Format answer', FORMAT),
 http('Log question', SB + '/rest/v1/kb_questions', 'supabaseApi', body="={{ JSON.stringify($('Format answer').first().json.record) }}", headers=[('Prefer', 'return=minimal')]),
 node('Reply to chat', 'n8n-nodes-base.set', 3.4, {'assignments': {'assignments': [
   {'id': nid(), 'name': 'output', 'value': "={{ $('Format answer').first().json.output }}", 'type': 'string'}]}, 'options': {}}),
]
by = {n['name']: n for n in ask}
by['Ask Claude']['onError'] = 'continueRegularOutput'      # Claude down -> polite fallback reply, never a silent failure
by['Log question']['onError'] = 'continueRegularOutput'    # a logging problem must not block the reply
by['Search Supabase']['alwaysOutputData'] = True           # no match -> still continue (Claude then says it found nothing)
save('Cargo KB - Assistant', 'CargoKBAsk000001', ask, 'KB_Assistant_workflow.json')
