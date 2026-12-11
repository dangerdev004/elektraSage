// Tests for the Build chat plumbing: the raw-netlist helpers and the server routes that forward to the circuit agent.
// The agent is replaced by a tiny stand-in HTTP server; no model, no ngspice. Run with: node tests/agent.test.mjs
import http from 'node:http';
import assert from 'node:assert/strict';
import { detectAnalysis, netlistTitle, lineCount } from '../src/sim/rawnetlist.js';

let n = 0;
const test = async (name, fn) => { await fn(); n++; console.log('ok -', name); };

await test('detectAnalysis: finds the first analysis line, ignores comments, case-insensitive', () => {
  assert.equal(detectAnalysis('* t\nR1 a 0 1k\n.tran 1u 1m\n.end'), 'tran');
  assert.equal(detectAnalysis('t\n.AC dec 10 1 1meg'), 'ac');
  assert.equal(detectAnalysis('t\n  .dc V1 0 5 0.1'), 'dc');
  assert.equal(detectAnalysis('t\n.op'), 'op');
  assert.equal(detectAnalysis('t\n* .tran 1u 1m\nR1 a 0 1k'), null);
  assert.equal(detectAnalysis('t\n.options reltol=1e-4\n.tran 1u 1m\n.ac dec 10 1 1k'), 'tran'); // first one wins
  assert.equal(detectAnalysis('t\r\n.tran 1u 1m\r\n'), 'tran');
  assert.equal(detectAnalysis('t\n.tranx 1u 1m'), null);
  assert.equal(detectAnalysis(undefined), null);
});

await test('netlistTitle and lineCount', () => {
  assert.equal(netlistTitle('* RC low-pass filter, fc = 1000 Hz\nR1 a b 1k'), 'RC low-pass filter, fc = 1000 Hz');
  assert.equal(netlistTitle('\n\nplain title\nR1'), 'plain title');
  assert.equal(netlistTitle('', 'x'), 'x');
  assert.equal(lineCount('a\n\nb\r\n c \n'), 3);
});

// ---- server routes with a stand-in agent ----
process.env.NGSPICE_BIN = 'ngspice-not-needed-here';
const { makeServer, buildAgentRequest, agentConfig } = await import('../server/server.mjs');

const seen = [];
let mode = 'ok';
const fake = http.createServer((rq, rs) => {
  let b = '';
  rq.on('data', (d) => { b += d; });
  rq.on('end', () => {
    seen.push({ method: rq.method, url: rq.url, body: b ? JSON.parse(b) : null });
    rs.setHeader('Content-Type', 'application/json');
    if (rq.url === '/health') return rs.end(JSON.stringify(mode === 'nospice'
      ? { status: 'ok', targets: ['circuitjs'], tools: { circuitjs: ['a'] } }
      : { status: 'ok', targets: ['circuitjs', 'spice'], tools: { circuitjs: ['a'], spice: ['rc_lowpass', 'boost_converter'] } }));
    if (rq.url === '/chat' && mode === 'bad') { rs.setHeader('Content-Type', 'text/plain'); return rs.end('oops not json'); }
    if (rq.url === '/chat' && mode === 'http500') { rs.statusCode = 500; return rs.end(JSON.stringify({ detail: 'model exploded' })); }
    if (rq.url === '/chat') {
      return rs.end(JSON.stringify({
        session_id: 'abc123', target: 'spice', reply: 'Generated `rc_lowpass`.',
        circuits: [
          { circuit: 'rc_lowpass', arguments: { cutoff_hz: 2000 }, saved_to: '/srv/private/output/x.cir', netlist: '* RC\nR1 a b 1k\n.tran 1u 1m\n.end\n' },
          { circuit: 'broken', arguments: {}, saved_to: 'x', netlist: 12345 },
        ],
      }));
    }
    if (rq.url.startsWith('/reset/')) return rs.end(JSON.stringify({ ok: true }));
    rs.statusCode = 404; rs.end('{}');
  });
});
await new Promise((r) => fake.listen(0, '127.0.0.1', r));
const srv = makeServer();
await new Promise((r) => srv.listen(0, '127.0.0.1', r));
const base = `http://127.0.0.1:${srv.address().port}`;
const post = (url, body, headers = { 'Content-Type': 'application/json' }) =>
  fetch(`${base}${url}`, { method: 'POST', headers, body: typeof body === 'string' ? body : JSON.stringify(body) });

await test('agent config: unreachable, reachable without the spice mode, ready', async () => {
  process.env.AGENT_URL = 'http://127.0.0.1:1';
  let c = await (await fetch(`${base}/api/agent/config`)).json();
  assert.deepEqual([c.reachable, c.ready], [false, false]);
  process.env.AGENT_URL = `http://127.0.0.1:${fake.address().port}/`; // trailing slash is tolerated
  mode = 'nospice';
  c = await (await fetch(`${base}/api/agent/config`)).json();
  assert.deepEqual([c.reachable, c.ready], [true, false]);
  mode = 'ok';
  c = await (await fetch(`${base}/api/agent/config`)).json();
  assert.deepEqual([c.reachable, c.ready, c.tools], [true, true, 2]);
});

await test('buildAgentRequest: validates, always targets spice', () => {
  assert.ok(buildAgentRequest({}).error);
  assert.ok(buildAgentRequest({ message: '   ' }).error);
  assert.ok(buildAgentRequest({ message: 'x'.repeat(4001) }).error);
  assert.ok(buildAgentRequest({ message: 'hi', sessionId: '../etc/passwd' }).error);
  assert.ok(buildAgentRequest({ message: 'hi', sessionId: 5 }).error);
  assert.deepEqual(buildAgentRequest({ message: ' hi ', sessionId: 'ab_1-C', target: 'circuitjs' }).payload, { message: 'hi', session_id: 'ab_1-C', target: 'spice' });
  assert.deepEqual(buildAgentRequest({ message: 'hi', sessionId: null }).payload, { message: 'hi', session_id: undefined, target: 'spice' });
});

await test('chat route: forwards to the agent, keeps good circuits, hides server file paths', async () => {
  seen.length = 0;
  const r = await post('/api/agent/chat', { message: 'rc lowpass 2k', sessionId: 'abc123' });
  assert.equal(r.status, 200);
  const j = await r.json();
  assert.equal(j.sessionId, 'abc123');
  assert.equal(j.reply, 'Generated `rc_lowpass`.');
  assert.equal(j.circuits.length, 1, 'the entry without a netlist string is dropped');
  assert.deepEqual(Object.keys(j.circuits[0]).sort(), ['arguments', 'circuit', 'netlist']);
  assert.ok(!JSON.stringify(j).includes('/srv/private'));
  assert.deepEqual(seen.at(-1), { method: 'POST', url: '/chat', body: { message: 'rc lowpass 2k', session_id: 'abc123', target: 'spice' } });
});

await test('chat route: refuses bad input, non-JSON, and reports agent failures as 502', async () => {
  assert.equal((await post('/api/agent/chat', { message: '' })).status, 400);
  assert.equal((await post('/api/agent/chat', 'not json')).status, 400);
  assert.equal((await post('/api/agent/chat', { message: 'hi' }, { 'Content-Type': 'text/plain' })).status, 415);
  mode = 'bad';
  let r = await post('/api/agent/chat', { message: 'hi' });
  assert.equal(r.status, 502);
  assert.match((await r.json()).error, /format this app does not understand/);
  mode = 'http500';
  r = await post('/api/agent/chat', { message: 'hi' });
  assert.equal(r.status, 502);
  assert.match((await r.json()).error, /HTTP 500: model exploded/);
  mode = 'ok';
  process.env.AGENT_URL = 'http://127.0.0.1:1';
  r = await post('/api/agent/chat', { message: 'hi' });
  assert.equal(r.status, 502);
  assert.match((await r.json()).error, /Could not reach the circuit agent/);
  process.env.AGENT_URL = `http://127.0.0.1:${fake.address().port}`;
});

await test('reset route: validates the session id and resets the spice conversation on the agent', async () => {
  seen.length = 0;
  assert.equal((await post('/api/agent/reset', { sessionId: '../x' })).status, 400);
  assert.equal((await post('/api/agent/reset', {})).status, 400);
  const r = await post('/api/agent/reset', { sessionId: 'abc123' });
  assert.equal(r.status, 200);
  assert.deepEqual(seen.at(-1), { method: 'POST', url: '/reset/abc123?target=spice', body: null });
});

srv.close();
fake.close();
delete process.env.AGENT_URL;
console.log(`\n${n} tests passed`);
