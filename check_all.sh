#!/bin/bash
# Run from the folder that contains spice_tier1, spice_tier2, spice_tier3.
# Calls each circuit function with its default values (no prompts), runs it in ngspice, 120 s limit each.
for t in spice_tier1 spice_tier2 spice_tier3; do
  for f in $t/*_spice.py; do
    n=$(basename "$f" .py)
    [ "$n" = "spice_common" ] && continue
    (cd "$t" && python3 -c "
import importlib, inspect
m = importlib.import_module('$n')
fns = [o for k, o in vars(m).items() if inspect.isfunction(o) and o.__module__ == m.__name__ and k != 'main' and not k.startswith('_')]
print(fns[0]())
" > "/tmp/$n.cir" 2>"/tmp/$n.err") || { echo "GENFAIL $n: $(tail -1 /tmp/$n.err)"; continue; }
    sed -i 's/^\.end$/.control\nrun\n.endc\n.end/' "/tmp/$n.cir"
    s=$(date +%s)
    out=$(timeout 120 ngspice -b "/tmp/$n.cir" 2>&1); rc=$?
    e=$(( $(date +%s) - s ))
    bad=$(echo "$out" | grep -i -E "error|unable|unknown|singular|too small|aborted" | head -1)
    if [ $rc -eq 124 ]; then echo "TIMEOUT $n (${e}s)"
    elif [ -n "$bad" ]; then echo "FAIL    $n (${e}s): $bad"
    else echo "ok      $n (${e}s)"; fi
  done
done
