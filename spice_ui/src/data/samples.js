// A few small example circuits so the canvas has something to show. These are my own
// placeholders, NOT CircuitJS1's circuit library (that list lives in a file I haven't seen).
// Each element: [type, x1, y1, x2, y2, value?]
// Sources: point 1 is the + terminal (the long plate / the end with the + sign).

export const SAMPLES = {
  rc: {
    title: 'RC low-pass filter',
    elements: [
      ['ACVoltageElm', 128, 160, 128, 256, '5 V, 100 Hz'],
      ['WireElm', 128, 160, 192, 160],
      ['ResistorElm', 192, 160, 288, 160, '1 kΩ'],
      ['WireElm', 288, 160, 352, 160],
      ['CapacitorElm', 352, 160, 352, 256, '1 µF'],
      ['WireElm', 128, 256, 352, 256],
      ['GroundElm', 128, 256, 128, 272],
      ['WireElm', 352, 160, 432, 160],
    ],
  },
  divider: {
    title: 'Resistor divider',
    elements: [
      ['DCVoltageElm', 112, 160, 112, 256, '10 V'],
      ['WireElm', 112, 160, 208, 160],
      ['ResistorElm', 208, 160, 208, 224, '1 kΩ'],
      ['ResistorElm', 208, 224, 208, 288, '2 kΩ'],
      ['WireElm', 208, 224, 288, 224],
      ['WireElm', 112, 256, 112, 288],
      ['WireElm', 112, 288, 208, 288],
      ['GroundElm', 208, 288, 208, 304],
    ],
  },
  led: {
    title: 'LED with series resistor',
    elements: [
      ['DCVoltageElm', 112, 160, 112, 256, '5 V'],
      ['WireElm', 112, 160, 192, 160],
      ['ResistorElm', 192, 160, 272, 160, '330 Ω'],
      ['LEDElm', 272, 160, 352, 160],
      ['WireElm', 352, 160, 352, 256],
      ['WireElm', 352, 256, 112, 256],
      ['GroundElm', 112, 256, 112, 272],
    ],
  },
  rectifier: {
    title: 'Half-wave rectifier',
    elements: [
      ['ACVoltageElm', 112, 160, 112, 256, '10 V, 50 Hz'],
      ['WireElm', 112, 160, 176, 160],
      ['DiodeElm', 176, 160, 256, 160],
      ['WireElm', 256, 160, 320, 160],
      ['ResistorElm', 320, 160, 320, 256, '1 kΩ'],
      ['WireElm', 320, 256, 112, 256],
      ['GroundElm', 112, 256, 112, 272],
    ],
  },
  amp: {
    title: 'Inverting amplifier',
    elements: [
      ['ACVoltageElm', 96, 176, 96, 256, '1 V, 1 kHz'],
      ['GroundElm', 96, 256, 96, 272],
      ['WireElm', 96, 176, 128, 176],
      ['ResistorElm', 128, 176, 208, 176, '1 kΩ'],
      ['WireElm', 208, 176, 224, 176],
      ['WireElm', 224, 176, 256, 176],
      ['OpAmpElm', 256, 192, 320, 192],
      ['WireElm', 224, 176, 224, 128],
      ['ResistorElm', 224, 128, 336, 128, '10 kΩ'],
      ['WireElm', 336, 128, 336, 192],
      ['WireElm', 320, 192, 336, 192],
      ['WireElm', 336, 192, 384, 192],
      ['WireElm', 256, 208, 256, 240],
      ['GroundElm', 256, 240, 256, 256],
    ],
  },
  dff: {
    title: 'D flip-flop (clocked sampling)',
    // DATA clock (130 Hz) and CLK clock (1 kHz). Q takes the value of D at each rising CLK edge.
    // SET and RST each come from a 5 V rail through a switch, with a 10 k pull-down so an OPEN switch
    // reads LOW. Click a switch to close it (SET or RST goes HIGH) and the result re-runs.
    // Analysis: Transient, step 20u, stop 20m. Plot n-nodes of D, CLK, Q.
    elements: [
      ['ClockElm', 192, 112, 176, 112, '5 V, 130 Hz'],
      ['WireElm', 192, 112, 224, 112],
      ['ClockElm', 192, 144, 176, 144, '5 V, 1 kHz'],
      ['WireElm', 192, 144, 224, 144],
      ['DFlipFlopElm', 224, 128, 320, 128],
      // SET input: rail - switch - SET pin, pull-down to ground
      ['RailElm', 272, 32, 272, 16, '5 V'],
      ['SwitchElm', 272, 32, 272, 64, undefined, { open: 'true' }],
      ['WireElm', 272, 64, 272, 80],
      ['ResistorElm', 272, 64, 240, 64, '10 kΩ'],
      ['GroundElm', 240, 64, 240, 80],
      // RST input
      ['WireElm', 272, 176, 272, 192],
      ['SwitchElm', 272, 192, 272, 224, undefined, { open: 'true' }],
      ['RailElm', 272, 224, 272, 240, '5 V'],
      ['ResistorElm', 272, 192, 240, 192, '10 kΩ'],
      ['GroundElm', 240, 192, 240, 208],
      // Q and Q-bar LEDs
      ['WireElm', 320, 112, 352, 112],
      ['ResistorElm', 352, 112, 416, 112, '1 kΩ'],
      ['LEDElm', 416, 112, 480, 112],
      ['GroundElm', 480, 112, 480, 128],
      ['WireElm', 320, 144, 352, 144],
      ['ResistorElm', 352, 144, 416, 144, '1 kΩ'],
      ['LEDElm', 416, 144, 480, 144],
      ['GroundElm', 480, 144, 480, 160],
    ],
  },
  nand: {
    title: 'NAND gate with logic inputs',
    // Click A or B to toggle it 0 / 1. Run once (Analysis: Operating Point); after that every click re-runs
    // and the lamp shows the output. The 10 k resistor only gives the circuit its ground reference.
    elements: [
      ['LogicInputElm', 192, 112, 176, 112],
      ['LogicInputElm', 192, 144, 176, 144],
      ['NandGateElm', 192, 128, 256, 128],
      ['LogicOutputElm', 256, 128, 272, 128],
      ['ResistorElm', 256, 128, 256, 192, '10 kΩ'],
      ['GroundElm', 256, 192, 256, 208],
    ],
  },
  timer555: {
    title: '555 astable (built-in 555 Timer)',
    // Ra 1 k, Rb 10 k, C 100 nF: f = 1.44 / ((Ra + 2 Rb) C), about 690 Hz. Nets are tied together by name
    // (labeled nodes). Analysis: Transient, step 20u, stop 20m. Plot out and thr.
    // The part is a behavioural model, not a transistor-level 555, so edge shapes and the exact frequency differ a little.
    elements: [
      ['TimerElm', 304, 208, 400, 208],
      ['GroundElm', 352, 256, 352, 272],
      ['LabeledNodeElm', 352, 160, 352, 144, 'vcc'],
      // TRIG and THR are tied together through the net name thr; CTRL goes to the 10 nF capacitor through net ctl
      ['WireElm', 304, 192, 272, 192], ['WireElm', 272, 192, 272, 160], ['LabeledNodeElm', 272, 160, 256, 160, 'thr'],
      ['WireElm', 304, 208, 288, 208], ['LabeledNodeElm', 288, 208, 272, 208, 'ctl'],
      ['WireElm', 304, 224, 272, 224], ['WireElm', 272, 224, 272, 256], ['LabeledNodeElm', 272, 256, 256, 256, 'thr'],
      // RESET is held high, OUT is the output, DIS is the discharge pin
      ['WireElm', 400, 192, 432, 192], ['WireElm', 432, 192, 432, 160], ['LabeledNodeElm', 432, 160, 448, 160, 'vcc'],
      ['WireElm', 400, 208, 416, 208], ['LabeledNodeElm', 416, 208, 432, 208, 'out'],
      ['WireElm', 400, 224, 432, 224], ['WireElm', 432, 224, 432, 256], ['LabeledNodeElm', 432, 256, 448, 256, 'dis'],
      ['DCVoltageElm', 96, 96, 96, 160, '5 V'],
      ['LabeledNodeElm', 96, 96, 96, 80, 'vcc'],
      ['GroundElm', 96, 160, 96, 176],
      ['ResistorElm', 208, 368, 208, 432, '1 kΩ'],
      ['LabeledNodeElm', 208, 368, 208, 352, 'vcc'],
      ['LabeledNodeElm', 208, 432, 208, 448, 'dis'],
      ['ResistorElm', 320, 368, 320, 432, '10 kΩ'],
      ['LabeledNodeElm', 320, 368, 320, 352, 'dis'],
      ['LabeledNodeElm', 320, 432, 320, 448, 'thr'],
      ['CapacitorElm', 448, 368, 448, 432, '100 nF'],
      ['LabeledNodeElm', 448, 368, 448, 352, 'thr'],
      ['GroundElm', 448, 432, 448, 448],
      ['CapacitorElm', 560, 368, 560, 432, '10 nF'],
      ['LabeledNodeElm', 560, 368, 560, 352, 'ctl'],
      ['GroundElm', 560, 432, 560, 448],
      ['ResistorElm', 688, 368, 688, 432, '10 kΩ'],
      ['LabeledNodeElm', 688, 368, 688, 352, 'out'],
      ['GroundElm', 688, 432, 688, 448],
    ],
  },
};

export const SAMPLE_MENU = [
  { folder: 'Basics', keys: ['rc', 'divider', 'led'] },
  { folder: 'Diodes', keys: ['rectifier'] },
  { folder: 'Digital', keys: ['nand', 'dff', 'timer555'] },
  { folder: 'Op-Amps', keys: ['amp'] },
];
