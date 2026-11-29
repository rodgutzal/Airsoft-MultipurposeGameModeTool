#!/usr/bin/env python3
"""Genera el diagrama eléctrico de hoja única (KiCad 7) de las opciones A y B.

Mismo circuito que el esquemático v0.8 (gen_sch.py), dibujado como una hoja de
bloques rotulados: dentro de cada bloque las conexiones van con cable y los
condensadores quedan unidos a los pines que desacoplan; las etiquetas de red se
usan solo para las señales que pasan de un bloque a otro y para los rieles
(+3V3, +5V, GND).

Uso: gen_diagrama.py salida.kicad_sch bom.csv A   (o B)
Necesita la librería de símbolos de KiCad en /usr/share/kicad/symbols.
Después de generar, la netlist debe coincidir con la de opcion_X/airsoft_tool_opcion_X.kicad_sch
(se compara con comparar_netlist.py).
"""
import re
import sys
import uuid as _uuid
from collections import Counter

LIBDIR = "/usr/share/kicad/symbols"
VARIANT = (sys.argv[3] if len(sys.argv) > 3 else "A").upper()
assert VARIANT in ("A", "B")
PROJECT = f"airsoft_tool_opcion_{VARIANT}_diagrama"
G = 2.54


def uid():
    return str(_uuid.uuid4())


ROOT_UUID = uid()


# ---------------------------------------------------------------- librerías
def extract_lib_symbol(lib, name):
    t = open(f"{LIBDIR}/{lib}.kicad_sym").read()
    i = t.find(f'(symbol "{name}"')
    if i < 0:
        sys.exit(f"no existe {lib}:{name}")
    d = 0
    j = i
    while True:
        c = t[j]
        if c == "(":
            d += 1
        elif c == ")":
            d -= 1
            if d == 0:
                break
        j += 1
    s = t[i : j + 1]
    ext = re.search(r'\(extends "([^"]+)"\)', s)
    if ext:
        # símbolo derivado: se toma el dibujo y los pines del padre con el nombre del hijo
        ps, pins = extract_lib_symbol(lib, ext.group(1))
        ps = ps.replace(f'(symbol "{lib}:{ext.group(1)}"', f'(symbol "{lib}:{name}"', 1)
        ps = ps.replace(f'(symbol "{ext.group(1)}_', f'(symbol "{name}_')
        return ps, pins
    pins = {}
    for m in re.finditer(
        r'\(pin \w+ \w+ \(at ([-\d.]+) ([-\d.]+) (\d+)\) \(length [\d.]+\)[\s\S]*?\(name "([^"]*)"[\s\S]*?\(number "([^"]*)"',
        s,
    ):
        x, y, a, _n, num = m.groups()
        pins[num] = (float(x), float(y), int(a))
    s = s.replace(f'(symbol "{name}"', f'(symbol "{lib}:{name}"', 1)
    return s, pins


def box_symbol(name, ref, left, right, width=25.4, desc=""):
    """Símbolo rectangular con pines pasivos. left/right: listas de (num, nombre)."""
    n = max(len(left), len(right))
    top = (n - 1) / 2 * G
    hw = width / 2
    pins = {}
    body = []
    for side, lst in (("L", left), ("R", right)):
        for i, e in enumerate(lst):
            if e is None:
                continue
            num, pname = e
            y = round(top - i * G, 2)
            if side == "L":
                x, a = -(hw + G), 0
            else:
                x, a = hw + G, 180
            pins[num] = (x, y, a)
            body.append(
                f'(pin passive line (at {x} {y} {a}) (length {G}) '
                f'(name "{pname}" (effects (font (size 1.27 1.27)))) '
                f'(number "{num}" (effects (font (size 1.27 1.27)))))'
            )
    ytop = top + G
    ybot = -top - G
    s = (
        f'(symbol "custom:{name}" (in_bom yes) (on_board yes)\n'
        f'  (property "Reference" "{ref}" (at 0 {ytop + 1.27} 0) (effects (font (size 1.27 1.27))))\n'
        f'  (property "Value" "{name}" (at 0 {ybot - 1.27} 0) (effects (font (size 1.27 1.27))))\n'
        f'  (property "Footprint" "" (at 0 0 0) (effects (font (size 1.27 1.27)) hide))\n'
        f'  (property "Datasheet" "" (at 0 0 0) (effects (font (size 1.27 1.27)) hide))\n'
        f'  (property "Description" "{desc}" (at 0 0 0) (effects (font (size 1.27 1.27)) hide))\n'
        f'  (symbol "{name}_0_1" (rectangle (start {-hw} {ytop}) (end {hw} {ybot}) '
        f'(stroke (width 0.254) (type default)) (fill (type background))))\n'
        f'  (symbol "{name}_1_1" {" ".join(body)})\n)'
    )
    return s, pins


LIB = {}  # lib_id -> (texto, pines)


def use_std(lib, name):
    lid = f"{lib}:{name}"
    if lid not in LIB:
        LIB[lid] = extract_lib_symbol(lib, name)
    return lid


def use_box(name, ref, left, right, width=25.4, desc=""):
    lid = f"custom:{name}"
    LIB[lid] = box_symbol(name, ref, left, right, width, desc)
    return lid



OFF_BOARD = set()
FOOTPRINT = {}

# ---------------------------------------------------------------- dibujo
ITEMS = []
BOM = []


def snap(v):
    return round(round(v / 1.27) * 1.27, 2)


OFF = [0.0, 0.0]


def origin(x, y):
    """Mueve el origen del bloque; después todo se escribe con coordenadas locales."""
    OFF[0], OFF[1] = round(round(x / 1.27) * 1.27, 2), round(round(y / 1.27) * 1.27, 2)


P = {}  # "REF.PIN" -> (x, y) de la punta del pin
LOCAL = {}  # "REF.PIN" -> red, pines que se cablean a mano dentro del bloque


def place(lid, ref, value, x, y, nets, stub=5.08, rot=0, fields=None, ref_at=None, val_at=None, local=(), mirror=False):
    """Coloca un símbolo y pone tramo + etiqueta en cada pin.
    nets: {num_pin: nombre_red | None (= no conectado)}
    local: pines sin tramo ni etiqueta; se unen con wire() a otros pines del mismo bloque.
    local="*" deja todos los pines conectados sin etiqueta."""
    x, y = snap(x + OFF[0]), snap(y + OFF[1])
    _txt, pins = LIB[lid]
    rj = vj = "(justify left)"
    if ref_at is None and lid.startswith("custom:"):
        top = max(p[1] for p in pins.values()) + G
        ref_at = (0, -(top + 2.54)); val_at = (0, top + 2.54)
        rj = vj = ""
    if lid.endswith("Q_NMOS_GSD") and ref_at is None:
        ref_at = (6.35, -1.27); val_at = (6.35, 1.27)
    if ref_at is not None and len(ref_at) == 3:
        rj = vj = ""; ref_at = ref_at[:2]; val_at = val_at[:2]
    fa = 0 if rot == 180 else (360 - rot) % 360
    if rot == 180 and rj == "(justify left)":
        rj = vj = "(justify right)"  # KiCad invierte la justificación con el símbolo girado 180°
    ref_at = ref_at or (3.81, -1.27)
    val_at = val_at or (3.81, 1.27)
    pin_uuids = " ".join(f'(pin "{n}" (uuid {uid()}))' for n in pins)
    extra = ""
    for k, v in (fields or {}).items():
        extra += f'  (property "{k}" "{v}" (at {x} {y} 0) (effects (font (size 1.27 1.27)) hide))\n'
    fp = ""  # A y B se arman con modulos y cable, sin PCB
    onb = "no" if ref in OFF_BOARD else "yes"
    ITEMS.append(
        f'(symbol (lib_id "{lid}") (at {x} {y} {rot}){" (mirror x)" if mirror else ""} (unit 1) (in_bom yes) (on_board {onb}) (dnp no) (uuid {uid()})\n'
        f'  (property "Reference" "{ref}" (at {x + ref_at[0]} {y + ref_at[1]} {fa}) (effects (font (size 1.27 1.27)) {rj}))\n'
        f'  (property "Value" "{value}" (at {x + val_at[0]} {y + val_at[1]} {fa}) (effects (font (size 1.27 1.27)) {vj}))\n'
        f'  (property "Footprint" "{fp}" (at {x} {y} 0) (effects (font (size 1.27 1.27)) hide))\n'
        f'  (property "Datasheet" "" (at {x} {y} 0) (effects (font (size 1.27 1.27)) hide))\n'
        f"{extra}"
        f"  {pin_uuids}\n"
        f'  (instances (project "{PROJECT}" (path "/{ROOT_UUID}" (reference "{ref}") (unit 1))))\n)'
    )
    BOM.append((ref, value, lid, fields or {}))
    for num, (px, py, a) in pins.items():
        # rotación del símbolo (solo 0 y 90 usados)
        if rot == 90:
            px, py, a = -py, px, (a + 90) % 360
        elif rot == 270:
            px, py, a = py, -px, (a + 270) % 360
        elif rot == 180:
            px, py, a = -px, -py, (a + 180) % 360
        if mirror:  # espejo sobre el eje X (de arriba abajo)
            py, a = -py, (360 - a) % 360
        sx, sy = round(x + px, 2), round(y - py, 2)  # el eje Y de la librería apunta hacia arriba
        P[f"{ref}.{num}"] = (sx, sy)
        # dirección del tramo: opuesta a la dirección hacia el cuerpo
        d = {0: (-1, 0), 90: (0, 1), 180: (1, 0), 270: (0, -1)}[a]
        net = nets.get(num, "__NC__")
        if net is None or net == "__NC__":
            if net == "__NC__" and num not in nets:
                print(f"aviso: {ref} pin {num} sin asignar", file=sys.stderr)
            ITEMS.append(f"(no_connect (at {round(sx,2)} {round(sy,2)}) (uuid {uid()}))")
            continue
        if local == "*" or num in local:
            LOCAL[f"{ref}.{num}"] = net
            continue
        ex, ey = round(sx + d[0] * stub, 2), round(sy + d[1] * stub, 2)
        ITEMS.append(
            f"(wire (pts (xy {round(sx,2)} {round(sy,2)}) (xy {ex} {ey})) "
            f"(stroke (width 0) (type default)) (uuid {uid()}))"
        )
        la = {(-1, 0): 180, (1, 0): 0, (0, 1): 270, (0, -1): 90}[d]
        just = "right" if la in (180, 270) else "left"
        ITEMS.append(
            f'(label "{net}" (at {ex} {ey} {la}) (fields_autoplaced) '
            f"(effects (font (size 1.27 1.27)) (justify {just})) (uuid {uid()}))"
        )


def text(s, x, y, size=1.27, bold=False):
    x, y = x + OFF[0], y + OFF[1]
    s = s.replace('"', "'")
    b = " bold" if bold else ""
    ITEMS.append(
        f'(text "{s}" (at {snap(x)} {snap(y)} 0) '
        f"(effects (font (size {size} {size}){b}) (justify left)) (uuid {uid()}))"
    )


SEGS = []  # tramos de cable dibujados con wire()/stub()


def _seg(a, b):
    if a == b:
        return
    SEGS.append((a, b))


def pt(p):
    """Punto global: pin ("U5.14") o coordenada local del bloque (x, y)."""
    if isinstance(p, str):
        return P[p]
    return (snap(p[0] + OFF[0]), snap(p[1] + OFF[1]))


def wire(*pts, v=False):
    """Cable entre pines ("U5.14") o puntos (x, y). Si dos puntos seguidos no están
    alineados se hace un codo: primero horizontal, o primero vertical con v=True."""
    q = [pt(p) for p in pts]
    for a, b in zip(q, q[1:]):
        if a[0] != b[0] and a[1] != b[1]:
            m = (a[0], b[1]) if v else (b[0], a[1])
            _seg(a, m)
            _seg(m, b)
        else:
            _seg(a, b)


def X(p):
    return pt(p)[0] - OFF[0]


def Y(p):
    return pt(p)[1] - OFF[1]


def label(net, p, d):
    """Etiqueta de red en el punto p; d = hacia dónde se escribe: L, R, U, D."""
    _label_g(net, pt(p), d)


def _label_g(net, g, d):
    x, y = g
    la = {"L": 180, "R": 0, "U": 90, "D": 270}[d]
    just = "right" if la in (180, 270) else "left"
    ITEMS.append(
        f'(label "{net}" (at {x} {y} {la}) (fields_autoplaced) '
        f"(effects (font (size 1.27 1.27)) (justify {just})) (uuid {uid()}))"
    )


def stub(p, d, net, n=5.08):
    """Tramo corto desde p hacia d con etiqueta al final (red que sale del bloque)."""
    x, y = pt(p)
    dx, dy = {"L": (-1, 0), "R": (1, 0), "U": (0, -1), "D": (0, 1)}[d]
    e = (round(x + dx * n, 2), round(y + dy * n, 2))
    _seg((x, y), e)
    _label_g(net, e, d)


def _on(p, a, b):
    """p está en el interior del tramo a-b."""
    return (p not in (a, b) and min(a[0], b[0]) <= p[0] <= max(a[0], b[0])
            and min(a[1], b[1]) <= p[1] <= max(a[1], b[1])
            and (a[0] == b[0] == p[0] or a[1] == b[1] == p[1]))


def junctions():
    """Parte los tramos en cada derivación (KiCad solo une cables por sus extremos),
    escribe los cables y pone punto de unión donde se juntan tres o más."""
    ends = {q for s in SEGS for q in s}
    pins = set(P.values())
    cuts = ends | pins
    segs = []
    for a, b in SEGS:
        mid = sorted((q for q in cuts if _on(q, a, b)), key=lambda q: abs(q[0] - a[0]) + abs(q[1] - a[1]))
        pts = [a] + mid + [b]
        segs += list(zip(pts, pts[1:]))
    cnt = Counter()
    for a, b in segs:
        cnt[a] += 1
        cnt[b] += 1
        ITEMS.append(
            f"(wire (pts (xy {a[0]} {a[1]}) (xy {b[0]} {b[1]})) "
            f"(stroke (width 0) (type default)) (uuid {uid()}))"
        )
    for p in pins:
        if p in cnt:
            cnt[p] += 1
    for (x, y), k in cnt.items():
        if k >= 3:
            ITEMS.append(f"(junction (at {x} {y}) (diameter 0) (color 0 0 0 0) (uuid {uid()}))")


def frame(x1, y1, x2, y2):
    x1, x2, y1, y2 = x1 + OFF[0], x2 + OFF[0], y1 + OFF[1], y2 + OFF[1]
    ITEMS.append(
        f"(rectangle (start {x1} {y1}) (end {x2} {y2}) "
        f"(stroke (width 0.2) (type dash)) (fill (type none)) (uuid {uid()}))"
    )



# ---------------------------------------------------------------- símbolos
R = use_std("Device", "R")
C = use_std("Device", "C")
LED = use_std("Device", "LED")
D = use_std("Device", "D")
SPK = use_std("Device", "Speaker")
CP = use_std("Device", "C_Polarized")
IND = use_std("Device", "L")
BAT = use_std("Device", "Battery_Cell")
SPST = use_std("Switch", "SW_SPST")
PUSH = use_std("Switch", "SW_Push")
MT = use_std("Regulator_Switching", "MT3608")

# Orden fisico de los headers, de arriba (antena) a abajo (USB). Coincide con
# Hw/docs/pinout_yd_esp32_s3.png; no reordenar sin revisar la tarjeta.
J1 = ["3V3", "3V3", "RST", "GPIO4", "GPIO5", "GPIO6", "GPIO7", "GPIO15", "GPIO16", "GPIO17",
      "GPIO18", "GPIO8", "GPIO3", "GPIO46", "GPIO9", "GPIO10", "GPIO11", "GPIO12", "GPIO13",
      "GPIO14", "5V", "GND"]
J3 = ["GND", "GPIO43_TX", "GPIO44_RX", "GPIO1", "GPIO2", "GPIO42", "GPIO41", "GPIO40", "GPIO39",
      "GPIO38", "GPIO37", "GPIO36", "GPIO35", "GPIO0", "GPIO45", "GPIO48", "GPIO47", "GPIO21",
      "GPIO20", "GPIO19", "GND", "GND"]
MCU = use_box(
    "ESP32-S3-DevKitC-1_N16R8", "U",
    [(str(i + 1), n) for i, n in enumerate(J1)],
    [(str(i + 23), n) for i, n in enumerate(J3)],
    width=30.48, desc="Tarjeta ESP32-S3-DevKitC-1 v1.1, headers J1 (izq) y J3 (der)",
)
MOD = use_box("LUORNG_V8_2x18650", "M",
              [("1", "BAT+"), ("2", "BAT-")],
              [("3", "5V OUT"), ("4", "GND"), ("5", "3V OUT")],
              width=25.4, desc="Shield LUORNG V8 para 2 celdas 18650 en paralelo, carga USB-C o micro USB, salidas 5 V 2.2 A y 3 V 1 A")
CHG = use_box("TP4056_USB-C_con_proteccion", "U",
              [("3", "B+"), ("4", "B-")],
              [("5", "OUT+"), ("6", "OUT-"), ("1", "IN+"), ("2", "IN-")],
              width=20.32, desc="Modulo cargador TP4056 + DW01 + FS8205 (IN+ e IN- son su conector USB-C)")
TFT_PINS = ["CS", "RS", "WR", "RD", "RST"] + [f"DB{i}" for i in range(16)] + [
    "SDCS", "BL", "VDD", "VDD", "GND", "GND", "5V", "MISO", "MOSI", "PEN", "F_CS", "T_CS", "CLK"]
TFT = use_box(
    "LCD_3.5in_ILI9486_16bit_34p", "DS",
    [(str(n), TFT_PINS[n - 1]) for n in range(1, 35, 2)],
    [(str(n), TFT_PINS[n - 1]) for n in range(2, 35, 2)],
    width=30.48, desc="Modulo TFT 3.5in 480x320 ILI9486, bus 8080 de 16 bits, touch XPT2046 por SPI, conector 2x17",
)
EXP = use_box(
    "MCP23017_SP", "U",
    [(str(n), f"GPB{n - 1}") for n in range(1, 9)] + [("12", "SCL"), ("13", "SDA"), ("11", "NC"),
     ("14", "NC"), ("9", "VDD"), ("10", "VSS")],
    [(str(n), f"GPA{n - 21}") for n in range(21, 29)] + [("20", "INTA"), ("19", "INTB"), ("18", "RESET"),
     ("17", "A2"), ("16", "A1"), ("15", "A0")],
    width=25.4, desc="Expansor de 16 E/S por I2C, DIP-28, 3.3 V",
)
KEY = use_box("Teclado_4x4", "KP",
              [(str(i + 1), f"F{i+1}") for i in range(4)] + [(str(i + 5), f"C{i+1}") for i in range(4)],
              [], width=12.7, desc="Teclado matricial de membrana 4x4")
BUF = use_box("74AHCT125", "U",
              [("2", "1A"), ("1", "~1OE"), ("5", "2A"), ("4", "~2OE"), ("9", "3A"), ("10", "~3OE"), ("12", "4A"), ("13", "~4OE")],
              [("14", "VCC"), ("7", "GND"), None, None, ("3", "1Y"), ("6", "2Y"), ("8", "3Y"), ("11", "4Y")],
              width=15.24, desc="Cuatro buffers con entrada TTL (VIH 2 V) alimentados a 5 V, DIP-14 (SN74AHCT125N)")
TIRA = use_box("Tira_WS2812B", "DS",
               [("2", "DIN"), None, ("4", "DOUT")], [("1", "+5V"), ("3", "GND")],
               width=15.24, desc="Tira LED RGB direccionable WS2812B 5 V")
# Modulo MAX98357A: VIN y GND separados 3 filas para que los condensadores queden entre ellos
AMP = use_box("MAX98357A_I2S_3W", "U",
              [("1", "VIN"), None, None, ("2", "GND"), ("3", "SD"), ("4", "GAIN"), ("5", "DIN"), ("6", "BCLK"), ("7", "LRC")],
              [("8", "OUT+"), ("9", "OUT-")],
              width=20.32, desc="Modulo amplificador I2S clase D MAX98357A, 3.2 W en 4 ohm a 5 V")

H = ((0, -3.81, 1), (0, 3.81, 1))
HR = dict(rot=90, ref_at=(0, -2.54, 1), val_at=(0, 2.54, 1))   # resistencia horizontal

# ================================================================ MICROCONTROLADOR
origin(0, 0)
frame(10, 25, 200, 165)
text("MICROCONTROLADOR: ESP32-S3-DevKitC-1 N16R8", 13, 29, 2, True)
mcu_nets = {
    "1": "+3V3", "2": "+3V3", "3": "ESP_EN",
    "4": "LCD_D0", "5": "LCD_D1", "6": "LCD_D2", "7": "LCD_D3", "8": "LCD_D4", "9": "LCD_D5",
    "10": "LCD_D6", "11": "LCD_D7", "12": "LCD_D8", "13": "LED_TIRA", "14": "TOUCH_MOSI",
    "15": "LCD_D9", "16": "VBAT_ADC", "17": "LCD_D10", "18": "LCD_D11", "19": "LCD_D12",
    "20": "LCD_D13", "21": "+5V", "22": "GND",
    "23": "GND", "24": "LED_ESTADO", "25": None, "26": "LCD_RS", "27": "LCD_WR", "28": "I2C_SCL",
    "29": "TOUCH_CS", "30": "I2S_BCLK", "31": "I2C_SDA", "32": "TOUCH_CLK", "33": None, "34": None,
    "35": None, "36": "I2S_DIN", "37": "I2S_LRC", "38": "TOUCH_MISO", "39": "LCD_D15",
    "40": "LCD_D14", "41": None, "42": None, "43": "GND", "44": "GND",
}
place(MCU, "U1", "ESP32-S3-DevKitC-1 N16R8", 75.0, 82.55, mcu_nets, stub=7.62,
      local=("13", "14", "24", "28", "31"))
XL, XR = X("U1.13") - 7.62, X("U1.24") + 7.62   # donde terminan los tramos con etiqueta
# GPIO3 (LED_TIRA) y GPIO46 (TOUCH_MOSI): pull-downs R6 y R9
place(R, "R6", "100k", 20.32, Y("U1.13") + 3.81, {"1": "LED_TIRA", "2": "GND"}, local=("1",))
place(R, "R9", "100k", 30.48, Y("U1.14") + 3.81, {"1": "TOUCH_MOSI", "2": "GND"}, local=("1",))
wire("U1.13", "R6.1"); wire("U1.14", "R9.1")
label("LED_TIRA", (XL, Y("U1.13")), "L"); label("TOUCH_MOSI", (XL, Y("U1.14")), "L")
# GPIO43: R21 y D5 (LED de estado)
place(R, "R21", "330", 120.65, Y("U1.24"), {"1": "LED_ESTADO", "2": "LED_ESTADO_A"}, local="*", **HR)
place(LED, "D5", "Verde 5 mm", 134.62, Y("U1.24"), {"1": "GND", "2": "LED_ESTADO_A"}, rot=180,
      ref_at=(0, -3.81, 1), val_at=(0, 3.81, 1), local=("2",))
wire("U1.24", "R21.1"); wire("R21.2", "D5.2")
# I2C: pull-ups R11 (SCL) y R10 (SDA) a 3V3
place(R, "R11", "4.7k", 152.4, Y("U1.28") - 3.81, {"1": "+3V3", "2": "I2C_SCL"}, local=("2",))
place(R, "R10", "4.7k", 158.75, Y("U1.31") + 3.81, {"1": "+3V3", "2": "I2C_SDA"}, rot=180, local=("2",),
      ref_at=(2.54, -1.27, 1), val_at=(2.54, 1.27, 1))
wire("U1.28", "R11.2"); wire("U1.31", "R10.2")
label("I2C_SCL", (XR, Y("U1.28")), "R"); label("I2C_SDA", (XR, Y("U1.31")), "R")
YN = 122
text("R6 y R9 mantienen en bajo GPIO3 (dato de las tiras) y GPIO46 (pin de arranque) mientras el micro arranca.", 13, YN)
text("R10 y R11: pull-ups del I2C hacia el expansor U6. R21 y D5: LED de estado en GPIO43 (U0TXD), activo en alto, ~3.6 mA.", 13, YN + 3)
text("Pantalla en bus 8080 de 16 bits (LCD_CAM), touch XPT2046 por SPI. Teclado, switches, boton, PEN y BL en U6 por I2C.", 13, YN + 7)
text("GPIO35-37 son de la PSRAM octal. GPIO19/20 son el USB nativo. GPIO44 libre (lo maneja el puente USB-UART de la tarjeta).", 13, YN + 10)
text("GPIO0, GPIO45 y GPIO46 son pines de arranque: solo cargas de alta impedancia. GPIO45 sin pull-up (en alto fija la flash a 1.8 V).", 13, YN + 13)
text("LED RGB de la tarjeta: GPIO38 en v1.1 (lleva TOUCH_CLK, en reposo bajo, el LED no enciende), GPIO48 en v1.0.", 13, YN + 16)
text("5V (pin 21) entra del bloque de alimentacion. Las dos tiras WS2812B van encadenadas en GPIO3.", 13, YN + 19)

# ================================================================ PANTALLA
origin(0, 0)
frame(395, 25, 584, 100)
text("PANTALLA TFT 3.5in, BUS DE 16 BITS, TOUCH SPI", 398, 29, 2, True)
tft_nets = {"1": "GND", "2": "LCD_RS", "3": "LCD_WR", "4": "LCD_RD", "5": "ESP_EN"}
tft_nets.update({str(6 + i): f"LCD_D{i}" for i in range(16)})
tft_nets.update({"22": "+3V3", "23": "LCD_BL", "24": "+3V3", "25": "+3V3", "26": "GND", "27": "GND",
                 "28": None, "29": "TOUCH_MISO", "30": "TOUCH_MOSI", "31": "TOUCH_PEN", "32": "+3V3",
                 "33": "TOUCH_CS", "34": "TOUCH_CLK"})
place(TFT, "DS1", "LCD 3.5in 480x320 ILI9486 2x17", 445.0, 63.5, tft_nets, stub=7.62, local=("4",))
# RD (pin 4) alto con R1
place(R, "R1", "10k", 505.0, Y("DS1.4") - 3.81, {"1": "+3V3", "2": "LCD_RD"}, local=("2",))
wire("DS1.4", (X("R1.2"), Y("DS1.4")), "R1.2")
text("CS a GND, RD alto con R1, RST al EN de la tarjeta.", 515, 38)
text("VDD (24, 25) a +3V3 del DevKit.", 515, 42)
text("5V (28) sin conectar: la retroiluminacion toma 3.3 V.", 515, 46)
text("SDCS y F_CS a 3V3.", 515, 50)
text("BL en U6 GPB4, PEN en U6 GPB3.", 515, 54)
text("Impares arriba, pares abajo; pin 1 = CS.", 515, 58)

# ================================================================ EXPANSOR Y TECLADO
frame(395, 105, 584, 180)
text("EXPANSOR I2C Y TECLADO 4x4", 398, 109, 2, True)
exp_nets = {"1": "SW_EQUIPO", "2": "SW_ARMADO", "3": "BTN_ACCION", "4": "TOUCH_PEN", "5": "LCD_BL",
            "6": None, "7": None, "8": None, "9": "+3V3", "10": "GND", "11": None,
            "12": "I2C_SCL", "13": "I2C_SDA", "14": None, "15": "GND", "16": "GND", "17": "GND",
            "18": "EXP_RESET", "19": None, "20": None}
exp_nets.update({str(21 + i): f"KEY_F{i + 1}" for i in range(4)})
exp_nets.update({str(25 + i): f"KEY_C{i + 1}" for i in range(4)})
place(EXP, "U6", "MCP23017-E/SP", 491.49, 143.51, exp_nets, stub=5.08,
      local=[str(n) for n in range(21, 29)] + ["9", "10", "15", "16", "17", "18"])
# Teclado: GPA0-GPA7 directo a KP1, pull-ups R17-R20 en las columnas
place(KEY, "KP1", "Teclado membrana 4x4", 566.42, Y("U6.21") + 8.89,
      {"1": "KEY_F1", "2": "KEY_F2", "3": "KEY_F3", "4": "KEY_F4",
       "5": "KEY_C1", "6": "KEY_C2", "7": "KEY_C3", "8": "KEY_C4"}, local="*")
for i in range(8):
    wire(f"U6.{21 + i}", f"KP1.{i + 1}")
YP = 114.3
for i, rr in enumerate(("R17", "R18", "R19", "R20")):
    xr = 515.62 + i * 10.16
    place(R, rr, "10k", xr, YP + 3.81, {"1": "+3V3", "2": f"KEY_C{i + 1}"}, local="*")
    wire(f"{rr}.2", (xr, Y(f"KP1.{i + 5}")))
wire("R17.1", "R20.1")
label("+3V3", "R17.1", "L")
# RESET con R7 a 3V3; A0-A2 a GND (dirección 0x20)
place(R, "R7", "10k", 525.78, Y("U6.18"), {"1": "+3V3", "2": "EXP_RESET"}, rot=270, local="*",
      ref_at=HR["ref_at"], val_at=HR["val_at"])
wire("U6.18", "R7.2")
stub("R7.1", "R", "+3V3", 2.54)
wire("U6.17", (509.27, Y("U6.17")), (509.27, Y("U6.15")), "U6.15")
wire("U6.16", (509.27, Y("U6.16")))
stub((509.27, Y("U6.15")), "D", "GND", 2.54)
# C9 entre VDD (9) y VSS (10) de U6
place(C, "C9", "100nF", 463.55, Y("U6.9") + 3.81, {"1": "+3V3", "2": "GND"}, local="*",
      ref_at=(-5.08, -1.27, 1), val_at=(-5.08, 1.27, 1))
wire("U6.9", (458.47, Y("U6.9")))
wire("U6.10", (468.63, Y("U6.10")), (468.63, Y("C9.2")), "C9.2")
label("+3V3", (458.47, Y("U6.9")), "L")
stub("C9.2", "L", "GND", 5.08)
text("U6 en 0x20 (A0-A2 a GND). INTA e INTB sin conectar: el firmware sondea por I2C. GPB5 a GPB7 libres.", 398, 176)

# ================================================================ ENTRADAS
frame(205, 125, 390, 175)
text("ENTRADAS: SWITCHES Y PUSH BUTTON", 208, 129, 2, True)
YI = 152.4
for x0, sw, sym, swv, rr, net in ((210.82, "SW1", SPST, "Selector de equipo", "R2", "SW_EQUIPO"),
                                  (269.24, "SW2", SPST, "Armado de bomba (llave)", "R3", "SW_ARMADO"),
                                  (327.66, "SW3", PUSH, "Push button de accion", "R4", "BTN_ACCION")):
    place(sym, sw, swv, x0 + 43.18, YI, {"1": net, "2": "GND"}, ref_at=H[0], val_at=H[1], local="*")
    place(R, rr, "10k", x0 + 27.94, YI - 3.81, {"1": "+3V3", "2": net}, local=("2",))
    wire((x0 + 15.24, YI), f"{sw}.1")
    label(net, (x0 + 15.24, YI), "L")
    wire(f"{sw}.2", (X(f"{sw}.2") + 2.54, YI), (X(f"{sw}.2") + 2.54, YI + 7.62))
    label("GND", (X(f"{sw}.2") + 2.54, YI + 7.62), "D")
place(C, "C1", "100nF", 327.66 + 20.32, YI + 3.81, {"1": "BTN_ACCION", "2": "GND"}, local=("1",),
      ref_at=(-5.08, -1.27, 1), val_at=(-5.08, 1.27, 1))
text("Pull-ups externos de 10k. Switch cerrado = nivel bajo. Se leen en U6 (GPB0 a GPB2). C1 filtra rebotes de SW3.", 208, 168)

# ================================================================ TIRAS
frame(395, 185, 584, 255)
text("TIRAS LED RGB WS2812B", 398, 189, 2, True)
place(BUF, "U5", "74AHCT125", 425.45, 213.36,
      {"1": "GND", "2": "LED_TIRA", "3": "TIRA1_5V", "4": "GND", "5": "GND", "6": None,
       "7": "GND", "8": None, "9": "GND", "10": "GND", "11": None, "12": "GND", "13": "GND", "14": "+5V"},
      local=("1", "3", "4", "5", "7", "9", "10", "12", "13", "14"))
# compuertas 2 a 4 sin uso y ~1OE: todos a GND por un mismo cable
XB = X("U5.1") - 2.54
for n in ("1", "5", "4", "9", "10", "12", "13"):
    wire(f"U5.{n}", (XB, Y(f"U5.{n}")))
wire((XB, Y("U5.1")), (XB, Y("U5.13")))
stub((XB, Y("U5.13")), "D", "GND", 2.54)
# C7 entre VCC (14) y GND (7) de U5
place(C, "C7", "100nF", X("U5.14") + 7.62, Y("U5.14") + 3.81, {"1": "+5V", "2": "GND"}, local="*")
wire("U5.14", "C7.1")
wire("U5.7", (X("U5.7") + 2.54, Y("U5.7")), (X("U5.7") + 2.54, Y("C7.2")), "C7.2")
wire("C7.1", (X("C7.1") + 5.08, Y("C7.1")))
label("+5V", (X("C7.1") + 5.08, Y("C7.1")), "R")
stub("C7.2", "R", "GND", 5.08)
# 1Y -> R5 -> DIN de DS2; DOUT de DS2 -> R8 -> DIN de DS3
place(TIRA, "DS2", "Tira WS2812B 15 LEDs", 500.38, Y("U5.3"),
      {"1": "+5V", "2": "TIRA1_DIN", "3": "GND", "4": "TIRA1_DOUT"}, local="*")
place(R, "R5", "330", 474.98, Y("U5.3"), {"1": "TIRA1_5V", "2": "TIRA1_DIN"}, local="*", **HR)
wire("U5.3", "R5.1"); wire("R5.2", "DS2.2")
place(TIRA, "DS3", "Tira WS2812B 15 LEDs", 500.38, Y("DS2.2") + 25.4,
      {"1": "+5V", "2": "TIRA2_DIN", "3": "GND", "4": None}, local=("1", "2", "3"))
place(R, "R8", "330", 482.6, Y("DS3.2") - 6.35, {"1": "TIRA1_DOUT", "2": "TIRA2_DIN"}, local="*",
      ref_at=(-3.81, -1.27, 1), val_at=(-3.81, 1.27, 1))
wire("DS2.4", (482.6, Y("DS2.4")), "R8.1")
wire("R8.2", (482.6, Y("DS3.2")), "DS3.2")
# C8 en el conector de DS2, entre +5V (1) y GND (3)
place(CP, "C8", "1000uF", X("DS2.1") + 10.16, Y("DS2.1") + 3.81, {"1": "+5V", "2": "GND"}, local="*")
wire("DS2.1", "C8.1")
wire("DS2.3", (X("DS2.3") + 5.08, Y("DS2.3")), (X("DS2.3") + 5.08, Y("C8.2")), "C8.2")
wire("C8.1", (X("C8.1") + 7.62, Y("C8.1")))
label("+5V", (X("C8.1") + 7.62, Y("C8.1")), "R")
stub("C8.2", "R", "GND", 7.62)
wire("DS3.1", (X("DS3.1") + 5.08, Y("DS3.1")))
label("+5V", (X("DS3.1") + 5.08, Y("DS3.1")), "R")
wire("DS3.3", (X("DS3.3") + 5.08, Y("DS3.3")))
label("GND", (X("DS3.3") + 5.08, Y("DS3.3")), "R")
text("Dato en GPIO3 (RMT), U5 lo sube a 5 V. LEDs 0-14 en DS2, 15-29 en DS3. Firmware limita las tiras a 600 mA.", 398, 250)

# ================================================================ AUDIO
origin(205, 25)
frame(0, 0, 185, 90)
text("AUDIO: MODULO MAX98357A Y BOCINA 4 OHM", 3, 4, 2, True)
place(AMP, "U4", "MAX98357A I2S", 110.0, 40.0,
      {"1": "+5V", "2": "GND", "3": "+3V3", "4": None, "5": "I2S_DIN", "6": "I2S_BCLK", "7": "I2S_LRC",
       "8": "SPK_P", "9": "SPK_N"},
      local=("1", "2", "8", "9"))
# C3 y C4 entre VIN y GND del modulo
for rr, val, sym, xc in (("C3", "470uF 10V", CP, 83.82), ("C4", "100nF", C, 71.12)):
    place(sym, rr, val, xc, Y("U4.1") + 3.81, {"1": "+5V", "2": "GND"}, local="*",
          ref_at=(3.81, -1.27), val_at=(3.81, 1.27))
wire("U4.1", "C3.1", "C4.1"); wire("U4.2", "C3.2", "C4.2")
stub("C4.1", "L", "+5V", 5.08); stub("C4.2", "L", "GND", 5.08)
# Bocina directa a OUT+ y OUT-
place(SPK, "LS1", "Bocina 4 ohm 3-5 W", 150.0, Y("U4.8"), {"1": "SPK_P", "2": "SPK_N"}, local="*",
      ref_at=(2.54, -6.35, 1), val_at=(2.54, 8.89, 1))
wire("U4.8", "LS1.1"); wire("U4.9", "LS1.2")
text("MAX98357A por I2S, 3.2 W en 4 ohm a 5 V. SD a 3V3 mezcla L+R, GAIN abierto = 9 dB.", 3, 70)
text("C3 y C4 pegados a VIN y GND del modulo. Salida sin filtro: cable corto y trenzado a la bocina.", 3, 73)
text("Pendiente: probar GAIN a GND o a VDD si hace falta mas volumen (se oye a 15 m al aire libre).", 3, 76)

# ================================================================ ALIMENTACION
origin(10, 180)
frame(0, 0, 380, 92)
if VARIANT == "A":
    text("ALIMENTACION (OPCION A): MODULO LUORNG V8 PARA 2 x 18650, SALIDA DE 5 V", 3, 4, 2, True)
    place(BAT, "BT1", "18650", 20.32, 38.1, {"1": "VBAT_POS", "2": "GND"}, local="*",
          ref_at=(0, 7.62, 1), val_at=(0, 10.16, 1))
    place(BAT, "BT2", "18650", 33.02, 38.1, {"1": "VBAT_POS", "2": "GND"}, local="*",
          ref_at=(0, 7.62, 1), val_at=(0, 10.16, 1))
    place(MOD, "M1", "LUORNG V8 18650 x2", 95.25, 35.56,
          {"1": "VBAT_POS", "2": "GND", "3": "+5V", "4": "GND", "5": None},
          ref_at=(0, -9.0, 1), val_at=(0, 11.5, 1), local=("1",))
    wire("BT1.1", "BT2.1", "M1.1")
    wire("BT1.2", "BT2.2"); stub("BT2.2", "D", "GND", 2.54)
    # divisor de bateria: R13/R14 desde el + de las celdas, C2 en el punto medio
    place(R, "R13", "100k", 45.72, 36.83, {"1": "VBAT_POS", "2": "VBAT_ADC"}, local="*")
    place(R, "R14", "100k", 45.72, 44.45, {"1": "VBAT_ADC", "2": "GND"}, local=("1",))
    place(C, "C2", "100nF", 53.34, 44.45, {"1": "VBAT_ADC", "2": "GND"}, local=("1",))
    wire("R13.2", "C2.1", (58.42, Y("C2.1")))
    label("VBAT_ADC", (58.42, Y("C2.1")), "R")
    text("M1 trae portapilas, carga USB-C o micro USB, boton ON/OFF y protecciones.", 3, 62)
    text("5V OUT (2.2 A nominales, 3 A de emergencia) al riel +5V y al pin 5V del DevKit. 3V OUT sin usar.", 3, 65)
    text("BAT+ y BAT-: contactos del portapilas, de ahi sale la medicion. BAT- y GND son comunes en el modulo (por confirmar).", 3, 68)
    text("R13/R14: 4.2 V de bateria -> 2.1 V en GPIO10 (ADC1).", 3, 72)
    text("Dejar el interruptor de modo del modulo en encendido continuo: en modo automatico se apaga con poca carga.", 3, 75)
    text("Consumo estimado ~0.9 A de bateria con las tiras en un color al 50%: unas 6.8 h nominales con 2 x 3000 mAh.", 3, 78)
    text("Pendiente: confirmar si el DevKit tiene diodo entre su USB y el pin 5V. Si no, no conectar USB con M1 encendido.", 3, 81)
else:
    text("ALIMENTACION (OPCION B): 1S2P 18650, CARGA USB-C, ELEVADOR A 5 V", 3, 4, 2, True)
    place(BAT, "BT1", "18650", 20.32, 38.1, {"1": "VBAT_CELDA", "2": "BAT_NEG"}, local="*",
          ref_at=(0, 7.62, 1), val_at=(0, 10.16, 1))
    place(BAT, "BT2", "18650", 33.02, 38.1, {"1": "VBAT_CELDA", "2": "BAT_NEG"}, local="*",
          ref_at=(0, 7.62, 1), val_at=(0, 10.16, 1))
    place(CHG, "U2", "TP4056 USB-C con proteccion", 76.2, 36.83,
          {"1": None, "2": None, "3": "VBAT_CELDA", "4": "BAT_NEG", "5": "VBAT_PROT", "6": "GND"},
          local=("3", "4", "5"), ref_at=(0, -7.62, 1), val_at=(0, 10.16, 1))
    wire("BT1.1", "BT2.1", "U2.3")
    wire("BT1.2", "BT2.2", "U2.4")
    place(SPST, "SW4", "Encendido", 102.87, Y("U2.5"), {"1": "VBAT_PROT", "2": "VBAT_SW"}, ref_at=H[0], val_at=H[1],
          local="*")
    wire("U2.5", "SW4.1")
    # divisor de bateria sobre VBAT_SW
    place(R, "R13", "100k", 113.03, Y("SW4.2") + 3.81, {"1": "VBAT_SW", "2": "VBAT_ADC"}, local="*")
    place(R, "R14", "100k", 113.03, Y("SW4.2") + 11.43, {"1": "VBAT_ADC", "2": "GND"}, local=("1",))
    place(C, "C2", "100nF", 120.65, Y("SW4.2") + 11.43, {"1": "VBAT_ADC", "2": "GND"}, local=("1",))
    wire("R13.2", "C2.1", (125.73, Y("C2.1")))
    label("VBAT_ADC", (125.73, Y("C2.1")), "R")
    # elevador MT3608: C5 en la entrada, L1 al SW, D4 al riel de 5 V, R15/R16 en FB, C6 en la salida
    place(MT, "U3", "MT3608", 167.64, 43.18,
          {"1": "SW_BOOST", "2": "GND", "3": "FB_5V", "4": "VBAT_SW", "5": "VBAT_SW", "6": None},
          ref_at=(0, -12.7, 1), val_at=(0, -10.16, 1), local=("1", "3", "4", "5"))
    YR = Y("SW4.2")
    place(C, "C5", "22uF 10V", 139.7, YR + 3.81, {"1": "VBAT_SW", "2": "GND"}, local=("1",))
    place(IND, "L1", "22uH 3A", 162.56, YR, {"1": "VBAT_SW", "2": "SW_BOOST"}, rot=90, local="*",
          ref_at=(0, -3.81, 1), val_at=(0, -6.35, 1))
    wire("SW4.2", "L1.1")
    wire((147.32, YR), (147.32, Y("U3.5")), "U3.5")
    wire((147.32, Y("U3.5")), (147.32, Y("U3.4")), "U3.4")
    wire("L1.2", (180.34, YR), (180.34, Y("U3.1")), "U3.1")
    place(D, "D4", "SS34", 190.5, Y("U3.1") - 3.81, {"1": "+5V", "2": "SW_BOOST"}, rot=270, local=("2",),
          ref_at=(2.54, -1.27, 1), val_at=(2.54, 1.27, 1))
    wire((180.34, Y("U3.1")), "D4.2")
    place(R, "R15", "100k", 198.12, Y("D4.1") + 3.81, {"1": "+5V", "2": "FB_5V"}, local="*")
    place(R, "R16", "13k", 198.12, Y("D4.1") + 11.43, {"1": "FB_5V", "2": "GND"}, local=("1",))
    place(C, "C6", "22uF 10V", 215.9, Y("D4.1") + 3.81, {"1": "+5V", "2": "GND"}, local=("1",))
    wire("D4.1", "R15.1", "C6.1", (X("C6.1") + 7.62, Y("C6.1")))
    label("+5V", (X("C6.1") + 7.62, Y("C6.1")), "R")
    wire("U3.3", (193.04, Y("U3.3")), (193.04, Y("R15.2")), "R15.2")
    text("Carga por el USB-C del TP4056 (IN+ e IN- son su conector). SW4 corta la salida OUT+ hacia el elevador.", 3, 62)
    text("D4 es el diodo del elevador y bloquea el retorno del USB del DevKit.", 3, 65)
    text("R13/R14: 4.2 V de bateria -> 2.1 V en GPIO10 (ADC1).", 3, 68)
    text("Consumo estimado ~0.9 A de bateria con tiras al 50%: unas 6.8 h nominales. Limitar tiras a 300 mA (MT3608).", 3, 72)
    text("MT3608: Vout = 0.6 V x (1 + R15/R16) = 5.2 V en el riel, con FB despues de D4. EN a VIN.", 3, 75)
    text("L1 con corriente de saturacion de 3 A o mas.", 3, 78)

# ================================================================ NOTAS
origin(0, 0)
text("Dos esquemas del mismo circuito: este diagrama de una hoja y el esquematico por etiquetas (gen_sch.py). La netlist es la misma.", 13, 280, 1.5, True)

# ---------------------------------------------------------------- salida
junctions()
used = {b[2] for b in BOM}
lib_txt = "\n".join(v[0] for k, v in LIB.items() if k in used)
POWER_NOTE = ("Alimentacion opcion A: modulo LUORNG V8 2x18650" if VARIANT == "A" else "Alimentacion opcion B: TP4056 + MT3608 discreto")
out = f"""(kicad_sch (version 20230121) (generator eeschema)
  (uuid {ROOT_UUID})
  (paper "A2")
  (title_block
    (title "Herramienta multiproposito para airsoft")
    (date "2026-11-29")
    (rev "v0.8-{VARIANT}")
    (comment 1 "Diagrama electrico, hoja unica: ESP32-S3-DevKitC-1 + TFT 3.5in paralela de 16 bits")
    (comment 2 "Modos: bandera, zona, rey de la colina, bomba, extraccion")
    (comment 3 "Dentro de cada bloque las conexiones van con cable; entre bloques, por etiqueta de red")
    (comment 4 "{POWER_NOTE}")
  )
  (lib_symbols
{lib_txt}
  )
{chr(10).join(ITEMS)}
  (sheet_instances (path "/" (page "1")))
)
"""
open(sys.argv[1], "w").write(out)

cnt = Counter(re.findall(r'\(label "([^"]+)"', out))
solas = sorted(n for n, k in cnt.items() if k < 2)
if solas:
    print("aviso: redes con una sola etiqueta:", solas, file=sys.stderr)

import csv
with open(sys.argv[2], "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["Referencia", "Valor", "Simbolo"])
    for ref, val, lid, _ in sorted(BOM, key=lambda b: (re.sub(r"\d", "", b[0]), int(re.sub(r"\D", "", b[0])))):
        w.writerow([ref, val, lid])
print("ok", len(ITEMS), "elementos,", len(cnt), "redes")
