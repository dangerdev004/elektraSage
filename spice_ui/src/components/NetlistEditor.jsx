import { useEffect, useState } from 'react';
import { detectAnalysis, lineCount } from '../sim/rawnetlist.js';

// A netlist the chat agent generated, as editable text. Run sends exactly this text to ngspice (the server still applies
// its usual safety checks) and shows the results under the canvas. Nothing here touches the schematic.
export function NetlistEditor({ doc, onRun, onClose }) {
  const [text, setText] = useState(doc.text);
  const [copied, setCopied] = useState(false);
  useEffect(() => { setText(doc.text); }, [doc]);
  const type = detectAnalysis(text);
  const copy = async () => {
    try { await navigator.clipboard.writeText(text); setCopied(true); setTimeout(() => setCopied(false), 1500); } catch { setCopied(false); }
  };
  const download = () => {
    const url = URL.createObjectURL(new Blob([text], { type: 'text/plain' }));
    const a = document.createElement('a');
    a.href = url;
    a.download = `${doc.name || 'circuit'}.cir`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  return (
    <div className="modal-backdrop" onPointerDown={onClose}>
      <div className="modal wide" onPointerDown={(e) => e.stopPropagation()}>
        <h3>{doc.name || 'Circuit'}: SPICE netlist (you can edit it)</h3>
        <textarea
          className="netlist textarea" rows={18} spellCheck={false} value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => e.stopPropagation()}
        />
        <p className="side-note">
          {lineCount(text)} lines. {type ? `Runs as a ${type} analysis.` : 'There is no analysis line (.tran, .ac, .dc or .op), so it cannot run yet.'}
        </p>
        <div className="modal-buttons">
          <button type="button" onClick={copy}>{copied ? 'Copied' : 'Copy'}</button>
          <button type="button" onClick={download}>Download</button>
          <button type="button" onClick={onClose}>Close</button>
          <button type="button" disabled={!type} onClick={() => onRun(text)}>Run</button>
        </div>
      </div>
    </div>
  );
}
