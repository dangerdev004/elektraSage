// Helpers for netlist text that did not come from the canvas (for example a circuit the chat agent generated).

/** The analysis a netlist asks for: 'tran' | 'ac' | 'dc' | 'op', or null. The first such line wins; comment lines never match. */
export function detectAnalysis(text) {
  for (const line of String(text ?? '').split(/\r?\n/)) {
    const m = /^\s*\.(tran|ac|dc|op)\b/i.exec(line);
    if (m) return m[1].toLowerCase();
  }
  return null;
}

/** The first non-empty line without its leading "*", as a short title. */
export function netlistTitle(text, fallback = 'netlist') {
  const first = String(text ?? '').split(/\r?\n/).find((l) => l.trim());
  return (first ? first.replace(/^\s*\*\s*/, '').trim().slice(0, 80) : '') || fallback;
}

export const lineCount = (text) => String(text ?? '').split(/\r?\n/).filter((l) => l.trim()).length;
