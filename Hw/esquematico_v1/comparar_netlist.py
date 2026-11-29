#!/usr/bin/env python3
"""Compara la conectividad de dos esquematicos de KiCad 7 (con kicad-cli).

Uso: comparar_netlist.py a.kicad_sch b.kicad_sch
Compara que pines quedan unidos entre si, sin importar el nombre de cada red,
y que los dos tengan los mismos componentes y valores.
"""
import re
import subprocess
import sys
import tempfile


def netlist(path):
    with tempfile.NamedTemporaryFile(suffix=".net") as f:
        subprocess.run(["kicad-cli", "sch", "export", "netlist", "-o", f.name, path], check=True,
                       capture_output=True)
        t = open(f.name).read()
    parts = {}
    for m in re.finditer(r'\(comp \(ref "([^"]+)"\)\s*\(value "([^"]*)"\)', t):
        parts[m.group(1)] = m.group(2)
    nets = {}
    for m in re.finditer(r'\(net \(code "?\d+"?\) \(name "([^"]*)"\)((?:\s*\(node [^\n]*\))+)', t):
        nodes = frozenset(re.findall(r'\(node \(ref "([^"]+)"\) \(pin "([^"]+)"\)', m.group(2)))
        if len(nodes) > 1:
            nets[nodes] = m.group(1)
    return parts, nets


pa, na = netlist(sys.argv[1])
pb, nb = netlist(sys.argv[2])
ok = True
if pa != pb:
    ok = False
    for r in sorted(set(pa) | set(pb)):
        if pa.get(r) != pb.get(r):
            print("componente distinto:", r, pa.get(r), "|", pb.get(r))
for nodes in sorted(set(na) - set(nb), key=lambda s: sorted(s)):
    ok = False
    print("solo en el primero:", na[nodes], sorted(nodes))
for nodes in sorted(set(nb) - set(na), key=lambda s: sorted(s)):
    ok = False
    print("solo en el segundo:", nb[nodes], sorted(nodes))
print("IGUALES" if ok else "DISTINTAS", f"({len(na)} y {len(nb)} redes con 2 o mas pines)")
sys.exit(0 if ok else 1)
