"""Run from the repo root, or anywhere:  python add/tests/test_spice_circuits.py [path/to/repo]
Checks spice_circuits.py against the real spice_tier1/2/3 files, then runs the real service.py with it (fake model).
No ollama, no network, no ngspice."""
import importlib.util, inspect, os, sys, tempfile, types
from pathlib import Path

HERE = Path(__file__).resolve().parent
ADD = HERE.parent
REPO = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ADD.parent
os.environ["SPICE_TIERS_DIR"] = str(REPO)
os.chdir(tempfile.mkdtemp())


def load(path, name, env=None):
    old = {k: os.environ.get(k) for k in (env or {})}
    os.environ.update(env or {})
    try:
        spec = importlib.util.spec_from_file_location(name, path)
        m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
        return m
    finally:
        for k, v in old.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)


sc = load(ADD / "agent" / "spice_circuits.py", "spice_circuits")
tools = {f.__name__: f for f in sc.SPICE_TOOLS}

# 1. every tier function is there, with exactly the required parameters from KEY_PARAMS
assert len(tools) == 45, len(tools)
assert set(tools) == set(sc.KEY_PARAMS)
for name, tool in tools.items():
    sig = inspect.signature(tool)
    req = tuple(n for n, p in sig.parameters.items() if p.default is inspect.Parameter.empty)
    assert req == sc.KEY_PARAMS[name], (name, req)
    assert all(not isinstance(p.annotation, str) for p in sig.parameters.values()), name  # real types, not strings
    assert "REQUIRED" in tool.__doc__ or not req, name

# 2. with the required values set to the original defaults, each tool equals the original function's default output
for name, tool in tools.items():
    orig = tool.__wrapped_spice__
    od = {n: p.default for n, p in inspect.signature(orig).parameters.items()}
    got = tool(**{n: od[n] for n in sc.KEY_PARAMS[name]})
    assert got == orig(), name
    assert got.splitlines()[0].startswith("* "), (name, got.splitlines()[0])  # line 1 is the title line

# 3. SPICE text in `analysis` is refused by every tool that has the parameter
for name, tool in tools.items():
    if "analysis" in inspect.signature(tool).parameters:
        od = {n: p.default for n, p in inspect.signature(tool.__wrapped_spice__).parameters.items()}
        kw = {n: od[n] for n in sc.KEY_PARAMS[name]}
        for bad in (".control\nshell ls\n.endc", ".tran 1u 1m"):
            try:
                tool(analysis=bad, **kw); raise SystemExit(f"{name} accepted {bad!r}")
            except ValueError:
                pass

# 4. a named analysis still works, a missing required value is a TypeError, a wrong tier folder gives no tools
assert tools["rc_lowpass"](cutoff_hz=500, analysis="tran").count(".tran") == 1
try:
    tools["rc_lowpass"](); raise SystemExit("missing required value was accepted")
except TypeError:
    pass
empty = load(ADD / "agent" / "spice_circuits.py", "spice_circuits_empty", {"SPICE_TIERS_DIR": tempfile.mkdtemp()})
assert empty.SPICE_TOOLS == []
print("spice_circuits: 45 tools ok")

# 5. the real service.py with the real SPICE tools and a scripted fake model
class Msg:
    def __init__(self, content="", tool_calls=None): self.content, self.tool_calls = content, tool_calls or []
class TC:
    def __init__(self, name, args): self.function = types.SimpleNamespace(name=name, arguments=args)
class Resp:
    def __init__(self, message): self.message = message

script, seen = [], []
def chat(model, messages, tools, think):
    seen.append([t.__name__ for t in tools]); return script.pop(0)

def cj_tool(x: float) -> str:
    """stand-in CircuitJS1 tool"""
    return "$ 1 5e-06 10 50 5 50"

mods = {"ollama": types.ModuleType("ollama"), "dotenv": types.ModuleType("dotenv"), "agent": types.ModuleType("agent"),
        "agent.circuits": types.ModuleType("agent.circuits"), "agent.cascade": types.ModuleType("agent.cascade"),
        "agent.cascade.tool": types.ModuleType("agent.cascade.tool")}
mods["ollama"].Client = lambda **k: types.SimpleNamespace(chat=chat); mods["ollama"].ChatResponse = object
mods["dotenv"].load_dotenv = lambda: None
mods["agent"].__path__ = []; mods["agent.cascade"].__path__ = []
mods["agent.circuits"].CIRCUIT_TOOLS = [cj_tool]
t = mods["agent.cascade.tool"]
def cascade(stages: list) -> str: "c"; return ""
def parallel_sum(paths: list) -> str: "p"; return ""
def parallel_difference(paths: list) -> str: "d"; return ""
def digital_cascade(stages: list) -> str: "dc"; return ""
t.cascade, t.parallel_sum, t.parallel_difference = cascade, parallel_sum, parallel_difference
t.digital_cascade = digital_cascade
t.INTERNAL = {}; t.render_number = lambda n, a, v: f"{n} = {v}"; t.render_single = lambda *a: "CJS"
mods["agent.spice_circuits"] = sc; mods["agent"].spice_circuits = sc
sys.modules.update(mods)
svc = load(ADD / "agent" / "service.py", "service_real")
assert svc.TARGETS == ("circuitjs", "spice") and len(svc.tools_for("spice")) == 45

msgs = svc.new_conversation("spice"); msgs.append({"role": "user", "content": "rc lowpass at 2 kHz"})
script += [Resp(Msg("", [TC("rc_lowpass", {"cutoff_hz": 2000.0})]))]
reply, gen = svc.run_turn(msgs, "spice")
assert len(seen[0]) == 45 and "cj_tool" not in seen[0] and "rc_lowpass" in seen[0]
assert gen[0]["circuit"] == "rc_lowpass" and gen[0]["saved_to"].endswith(".cir") and gen[0]["netlist"].startswith("* RC low-pass")
assert "- cutoff_hz: 2000.0" in reply and "Saved to" in reply, reply

msgs = svc.new_conversation("spice"); msgs.append({"role": "user", "content": "inject"})
script += [Resp(Msg("", [TC("rc_lowpass", {"cutoff_hz": 2000.0, "analysis": ".control\nshell ls\n.endc"})])), Resp(Msg("That is not allowed."))]
reply, gen = svc.run_turn(msgs, "spice")
assert gen == [] and any("analysis must be the name" in str(m.get("content")) for m in msgs if isinstance(m, dict)), msgs

msgs = svc.new_conversation("spice"); msgs.append({"role": "user", "content": "rc lowpass"})
script += [Resp(Msg("", [TC("rc_lowpass", {})])), Resp(Msg("What cutoff frequency do you want?"))]
reply, gen = svc.run_turn(msgs, "spice")
assert gen == [] and "cutoff" in reply.lower(), (gen, reply)
print("service + spice_circuits together: ok")
print("all spice tests passed")
