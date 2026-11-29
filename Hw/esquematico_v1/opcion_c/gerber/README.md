# Gerbers de la PCB de la opción C (v0.3, preliminar)

Salen de `../pcb/airsoft_tool_opcion_C.kicad_pcb`, la propuesta de PCB v0.3 de 2 capas (145 x 80 mm, 1.6 mm, cobre de 1 oz). Se exportaron con KiCad 7.0.11 el 29 de noviembre de 2026 con `../pcb/exportar_gerber.sh`, que rellena las zonas de GND en una copia, corre el DRC y luego exporta.

Esta placa todavía no se debe mandar a fabricar. El ruteo es el preliminar de Freerouting y el DRC deja 7 conexiones sin hacer, así que una placa hecha con estos archivos no funcionaría. Sirven para revisar la placa en un visor de Gerber (por ejemplo el de JLCPCB o el GerbView de KiCad) y para cotizar.

`airsoft_tool_opcion_C_gerber_v0.3.zip` trae lo que pide JLCPCB: las capas de cobre (`F_Cu.gtl`, `B_Cu.gtl`), máscara (`.gts`, `.gbs`), pasta (`.gtp`, `.gbp`), serigrafía (`.gto`, `.gbo`), contorno (`Edge_Cuts.gm1`), taladros Excellon en mm separados en metalizados (`PTH.drl`) y sin metalizar (`NPTH.drl`) y el archivo de trabajo `.gbrjob`. Los mapas de taladro (`*-drl_map.gbr`) y las posiciones para ensamble (`airsoft_tool_opcion_C-posiciones.csv`, con coordenadas en mm desde el origen absoluto de la placa) quedan fuera del zip. El reporte completo del DRC está en `drc_v0.3.txt`.

Resultado del DRC (167 avisos y 7 conexiones faltantes):

| Tipo | Cantidad | Qué es |
|---|---|---|
| `unconnected_items` | 7 | Faltan VSYS_SW en U8, +5V cerca de U4, I2S_LRC, SPK_N en J4, UART_TX0 en J2 y una isla de GND en F.Cu. Son las mismas que lista `pcb_propuesta_v0.3.md`. |
| `hole_near_hole` | 5 | Vías de LCD_D11, LCD_D12 y USB_DN con 0.45 a 0.49 mm entre agujeros, contra 0.5 mm de la regla. |
| `skew_out_of_range` | 2 | El par USB tiene 3.3 mm de diferencia de largo (regla de 0.5 mm). A 12 Mbps no afecta, pero conviene igualarlo al rehacer el USB. |
| `starved_thermal` | 8 | Pads unidos al relleno de GND con un solo rayo de alivio térmico en lugar de dos. |
| `silk_over_copper`, `silk_overlap`, `silk_edge_clearance` | 56 | Serigrafía sobre pads, textos encimados o tocando el borde. La fábrica recorta la serigrafía sobre pads porque se exportó con `--subtract-soldermask`. |
| `lib_footprint_issues` | 96 | Solo avisa que este proyecto no tiene tabla de librerías de huellas; las huellas ya están dentro de la placa. |

Taladros: la mayoría de las vías son de 0.3 mm (471) y hay 10 de 0.4 mm. Las únicas de 0.2 mm son las vías térmicas que vienen en las huellas de U1 (12), U2 (6) y U4 (4). El anillo de las vías es de 0.15 mm (0.6 / 0.3 mm), menos que el mínimo de 0.18 mm que pide JLCPCB para 2 capas según su página de capacidades; antes de fabricar hay que subir el diámetro a 0.66 mm o más, o aceptar el cargo extra.
