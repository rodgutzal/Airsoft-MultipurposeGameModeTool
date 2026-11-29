# Opción A

Esquemático `airsoft_tool_opcion_A.kicad_sch` (KiCad 7) y vista rápida en `airsoft_tool_opcion_A.pdf`. La descripción del circuito, la asignación de pines y la lista de materiales (`../lista_materiales_v0.8.xlsx`, una hoja por opción) están en `../README.md`. Se genera con `python3 ../gen_sch.py airsoft_tool_opcion_A.kicad_sch bom.csv A` desde esta carpeta.

Esta opción no tiene PCB propia, por eso no hay Gerbers. Se arma con el ESP32-S3-DevKitC-1 y módulos comprados (pantalla, MAX98357A, módulo LUORNG V8) unidos con cable o en placa perforada. Para tener Gerbers haría falta diseñar una placa base donde se sueldan el DevKit y los módulos por sus headers, con el MCP23017, el 74AHCT125, los pull-up y los conectores; el esquemático ya tiene las conexiones, faltaría asignar huellas, colocar y rutear.
