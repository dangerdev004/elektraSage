import { useEffect, useRef, useState } from 'react';
import { lineCount } from '../sim/rawnetlist.js';
import { drawable } from '../data/layouts.js';

// Two modes. ASK chats with your own model about the current circuit (/api/chat -> CHAT_URL), as before.
// BUILD talks to the circuit agent (/api/agent/chat -> the "spice" mode of the add/ service): it asks for the values it
// needs and replies with a generated SPICE netlist, which opens in an editable box with Run.
// The two conversations are kept apart. Clear empties the one you are looking at.
export function ChatPanel({ getNetlist, onNetlist, onDraw }) {
  const [mode, setMode] = useState('ask');
  const [asked, setAsked] = useState([]);
  const [built, setBuilt] = useState([]);
  const [sessionId, setSessionId] = useState(null);
  const [text, setText] = useState('');
  const [withCircuit, setWithCircuit] = useState(true);
  const [busy, setBusy] = useState(false);
  const [cfg, setCfg] = useState(null);
  const [agent, setAgent] = useState(null);
  const end = useRef(null);

  useEffect(() => {
    fetch('/api/chat/config').then((r) => r.json()).then(setCfg).catch(() => setCfg({ configured: false, offline: true }));
    fetch('/api/agent/config').then((r) => r.json()).then((a) => { setAgent(a); if (a.ready) setMode('build'); })
      .catch(() => setAgent({ ready: false, reachable: false }));
  }, []);
  const msgs = mode === 'build' ? built : asked;
  const setMsgs = mode === 'build' ? setBuilt : setAsked;
  useEffect(() => { end.current?.scrollIntoView?.({ block: 'end' }); }, [asked, built, busy, mode]);

  const ready = mode === 'build' ? !!agent?.ready : (cfg ? cfg.configured : true);
  const add = (m) => setMsgs((list) => [...list, m]);

  const sendAsk = async (content) => {
    const history = [...asked.filter((m) => !m.error), { role: 'user', content }];
    const context = withCircuit ? getNetlist() : undefined;
    const r = await fetch('/api/chat', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ messages: history.slice(-30), context }),
    });
    const body = await r.json().catch(() => ({}));
    if (!r.ok) add({ role: 'assistant', content: body.error ?? `HTTP ${r.status}`, error: true });
    else add({ role: 'assistant', content: body.reply });
  };

  const sendBuild = async (content) => {
    const r = await fetch('/api/agent/chat', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message: content, sessionId }),
    });
    const body = await r.json().catch(() => ({}));
    if (!r.ok) { add({ role: 'assistant', content: body.error ?? `HTTP ${r.status}`, error: true }); return; }
    if (body.sessionId) setSessionId(body.sessionId);
    const circuits = Array.isArray(body.circuits) ? body.circuits : [];
    add({ role: 'assistant', content: body.reply, circuits });
    if (circuits.length) onNetlist?.(circuits[circuits.length - 1], false); // keep the newest one ready; the button opens it
  };

  const send = async () => {
    const content = text.trim();
    if (!content || busy) return;
    add({ role: 'user', content });
    setText('');
    setBusy(true);
    try {
      await (mode === 'build' ? sendBuild(content) : sendAsk(content));
    } catch (e) {
      add({ role: 'assistant', content: `Could not reach the server (${e.message}). Start it with "npm run server".`, error: true });
    } finally { setBusy(false); }
  };

  const clear = async () => {
    if (mode === 'build') {
      const sid = sessionId;
      setSessionId(null);
      setBuilt([]);
      if (sid) fetch('/api/agent/reset', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ sessionId: sid }) }).catch(() => {});
    } else setAsked([]);
  };

  const modeButton = (key, label) => (
    <button type="button" className={`mini${mode === key ? ' on' : ''}`} onClick={() => setMode(key)} aria-pressed={mode === key}>{label}</button>
  );

  return (
    <div className="chat">
      <div className="chat-head">
        <span className="side-label chat-title">
          {mode === 'build' ? 'Build circuits' : `Chat${cfg?.configured ? ` · ${cfg.model || cfg.host}` : ''}`}
        </span>
        <span className="chat-modes">
          {modeButton('build', 'Build')}
          {modeButton('ask', 'Ask')}
          <button type="button" className="mini" onClick={clear} disabled={!msgs.length}>Clear</button>
        </span>
      </div>
      <div className="chat-log">
        {mode === 'ask' && cfg && !cfg.configured && (
          <p className="side-note">{cfg.offline ? 'The server is not reachable.' : <>Chat is not set up. Start the server with <code>CHAT_URL</code> pointing at your model (see the README).</>}</p>
        )}
        {mode === 'build' && agent && !agent.ready && (
          <p className="side-note">
            {agent.reachable
              ? <>The circuit agent is running but has no SPICE mode. Check that <code>agent/spice_circuits.py</code> loads.</>
              : <>The circuit agent is not reachable at <code>{agent.url || 'AGENT_URL'}</code>. Start the add/ service, or set <code>AGENT_URL</code>.</>}
          </p>
        )}
        {mode === 'build' && agent?.ready && !built.length && (
          <p className="side-note">Describe a circuit, for example "RC low-pass filter at 2 kHz" or "boost converter 5 V to 12 V at 0.5 A". I ask for the key values and use defaults for the rest.</p>
        )}
        {msgs.map((m, i) => (
          <div key={i} className={`chat-msg ${m.role}${m.error ? ' error' : ''}`}>
            {m.content}
            {m.circuits?.map((c, j) => (
              <div key={j}>
                <button type="button" className="mini" onClick={() => onNetlist?.(c, true)}>
                  Edit / Run {c.circuit} ({lineCount(c.netlist)} lines)
                </button>
                {drawable(c.circuit) && (
                  <button type="button" className="mini" onClick={() => onDraw?.(c)}>Draw on canvas</button>
                )}
              </div>
            ))}
          </div>
        ))}
        {busy && <div className="chat-msg assistant dim">Thinking…</div>}
        <div ref={end} />
      </div>
      {mode === 'ask' && (
        <label className="chat-opt"><input type="checkbox" checked={withCircuit} onChange={(e) => setWithCircuit(e.target.checked)} /> Send circuit netlist</label>
      )}
      <textarea
        className="chat-input" rows={3} value={text}
        placeholder={mode === 'build' ? 'Describe the circuit to build…' : 'Ask about this circuit…'}
        disabled={!ready}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(); } e.stopPropagation(); }}
      />
      <button type="button" className="top-button" onClick={send} disabled={busy || !text.trim() || !ready}>Send</button>
    </div>
  );
}
