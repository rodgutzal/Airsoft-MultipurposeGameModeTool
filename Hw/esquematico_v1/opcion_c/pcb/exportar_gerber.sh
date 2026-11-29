#!/bin/sh
# Exporta Gerbers, taladros y posiciones de la PCB de la opcion C a ../gerber.
# Uso (desde Hw/esquematico_v1/opcion_c/pcb): sh exportar_gerber.sh
# Necesita KiCad 7 (kicad-cli y el modulo pcbnew de Python, en Ubuntu 24.04 con /usr/bin/python3.12).
set -e
B=airsoft_tool_opcion_C
T=$(mktemp -d)
cp $B.kicad_pro $B.kicad_dru "$T"/
# Rellena las zonas de GND en una copia; kicad-cli no las rellena por si solo.
python3.12 -c "import sys,pcbnew; b=pcbnew.LoadBoard(sys.argv[1]); pcbnew.ZONE_FILLER(b).Fill(b.Zones()); b.Save(sys.argv[2])" $B.kicad_pcb "$T/$B.kicad_pcb"
python3.12 -c "import sys,pcbnew; b=pcbnew.LoadBoard(sys.argv[1]); pcbnew.WriteDRCReport(b, sys.argv[2], pcbnew.EDA_UNITS_MILLIMETRES, True)" "$T/$B.kicad_pcb" "$T/drc.txt"
G=../gerber
rm -f $G/$B-* $G/*.zip
kicad-cli pcb export gerbers -o $G/ -l F.Cu,B.Cu,F.Paste,B.Paste,F.Silkscreen,B.Silkscreen,F.Mask,B.Mask,Edge.Cuts --subtract-soldermask "$T/$B.kicad_pcb"
kicad-cli pcb export drill -o $G/ --format excellon --excellon-separate-th --generate-map --map-format gerberx2 --drill-origin absolute --excellon-units mm "$T/$B.kicad_pcb"
kicad-cli pcb export pos -o $G/$B-posiciones.csv --format csv --units mm --side both "$T/$B.kicad_pcb"
sed "s#$T/##" "$T/drc.txt" > $G/drc_v0.3.txt
cd $G && zip -q -j ${B}_gerber_v0.3.zip *.gtl *.gbl *.gts *.gbs *.gtp *.gbp *.gto *.gbo *.gm1 *.drl *.gbrjob
rm -rf "$T"
