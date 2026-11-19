"""Pure-Python SVG Barcode (Code-128) and QR Code Generator for Laboratory Specimen Labels.

Zero external dependencies. Generates resolution-independent vector SVG graphics
tailored for thermal roll printers (50x25mm, 100x50mm) and A4 laser/inkjet sticker sheets.
"""

import html

# =============================================================================
# Code-128 (Subset B) Pure-Python SVG Generator
# =============================================================================
CODE128_B_PATTERNS: list[str] = [
    "212222",
    "222122",
    "222221",
    "121223",
    "121322",
    "131222",
    "122213",
    "122312",
    "132212",
    "221213",
    "221312",
    "231212",
    "112232",
    "122132",
    "122231",
    "113222",
    "123122",
    "123221",
    "223211",
    "221132",
    "221231",
    "213212",
    "223112",
    "312131",
    "311222",
    "321122",
    "321221",
    "312212",
    "322112",
    "322211",
    "212123",
    "212321",
    "232121",
    "111323",
    "131123",
    "131321",
    "112313",
    "132113",
    "132311",
    "211313",
    "231113",
    "231311",
    "112133",
    "112331",
    "132131",
    "113123",
    "113321",
    "133121",
    "313121",
    "211331",
    "231131",
    "213113",
    "213311",
    "213131",
    "311123",
    "311321",
    "331121",
    "312113",
    "312311",
    "332111",
    "314111",
    "221411",
    "431111",
    "111224",
    "111422",
    "121124",
    "121421",
    "141122",
    "141221",
    "112214",
    "112412",
    "122114",
    "122411",
    "142112",
    "142211",
    "241211",
    "221114",
    "413111",
    "241112",
    "134111",
    "111242",
    "121142",
    "121241",
    "114212",
    "124112",
    "124211",
    "411212",
    "421112",
    "421211",
    "212141",
    "214121",
    "412121",
    "111143",
    "111341",
    "131141",
    "114113",
    "114311",
    "411113",
    "411311",
    "113141",
    "114131",
    "311141",
    "411131",
    "211412",
    "211214",
    "211232",
    "2331112",
]
START_B = 104
STOP = 106


def generate_code128_svg(
    text_data: str,
    height: int = 40,
    module_width: float = 1.0,
    show_text: bool = True,
) -> str:
    """Generates a clean vector SVG for a Code-128 barcode."""
    safe_text = "".join(c for c in text_data if 32 <= ord(c) <= 126)
    if not safe_text:
        safe_text = "SAMPLE"

    # Encoding with Start Code B
    values = [START_B]
    values.extend(ord(c) - 32 for c in safe_text)

    # Checksum calculation
    checksum = values[0] + sum(i * val for i, val in enumerate(values[1:], start=1))
    values.append(checksum % 103)
    values.append(STOP)

    # Convert pattern sequence to bar/space widths
    rects: list[str] = []
    x_pos = 10.0  # Quiet zone
    bar_height = height - (14 if show_text else 0)

    for val in values:
        pat = CODE128_B_PATTERNS[val]
        is_bar = True
        for digit in pat:
            w = int(digit) * module_width
            if is_bar:
                rects.append(
                    f'<rect x="{x_pos:.1f}" y="2" width="{w:.1f}" height="{bar_height}" fill="#000" />'
                )
            x_pos += w
            is_bar = not is_bar

    total_width = x_pos + 10.0  # End quiet zone

    text_element = ""
    if show_text:
        text_element = (
            f'<text x="{total_width / 2:.1f}" y="{height - 2}" '
            f'font-family="monospace, sans-serif" font-size="10" '
            f'font-weight="bold" text-anchor="middle" fill="#000">{html.escape(safe_text)}</text>'
        )

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total_width:.1f} {height}" '
        f'width="100%" height="{height}px" shape-rendering="crispEdges">\n'
        f'  <rect width="100%" height="100%" fill="#fff" />\n'
        f"  {''.join(rects)}\n"
        f"  {text_element}\n"
        f"</svg>"
    )


# =============================================================================
# Pure-Python Vector QR Matrix Generator for Opaque SMP-TOKENs
# =============================================================================
# Reed-Solomon Galois Field GF(256) tables with primitive polynomial 0x11D (285)
GF_EXP = [0] * 512
GF_LOG = [0] * 256
_x = 1
for _i in range(255):
    GF_EXP[_i] = _x
    GF_LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    GF_EXP[_i] = GF_EXP[_i - 255]


def _gf_mul(x: int, y: int) -> int:
    return 0 if x == 0 or y == 0 else GF_EXP[GF_LOG[x] + GF_LOG[y]]


def _rs_generator_poly(degree: int) -> list[int]:
    g = [1]
    for i in range(degree):
        root = GF_EXP[i]
        next_g = [0] * (len(g) + 1)
        for j, coeff in enumerate(g):
            next_g[j] ^= _gf_mul(coeff, root)
            next_g[j + 1] ^= coeff
        g = next_g
    return g


def _rs_encode(data: list[int], ec_len: int) -> list[int]:
    gen = _rs_generator_poly(ec_len)
    msg = data + [0] * ec_len
    for i in range(len(data)):
        lead = msg[i]
        if lead != 0:
            for j in range(len(gen)):
                msg[i + j] ^= _gf_mul(gen[j], lead)
    return msg[len(data) :]


class PureQRCode:
    """Standard Model 2 QR Code generator (Version 3 or Version 4, Medium EC)."""

    def __init__(self, data_str: str) -> None:
        self.raw_data = data_str.encode("utf-8")
        data_len = len(self.raw_data)
        # V3 M can store up to 55 bytes, V4 M stores up to 80 bytes
        if data_len <= 53:
            self.version = 3
            self.size = 29
            self.total_codewords = 70
            self.data_codewords = 44
            self.ec_codewords = 26
            self.align_pos = [6, 22]
        else:
            self.version = 4
            self.size = 33
            self.total_codewords = 100
            self.data_codewords = 64
            self.ec_codewords = 36
            self.align_pos = [6, 26]

        self.modules: list[list[bool | None]] = [[None] * self.size for _ in range(self.size)]
        self._build_matrix()

    def _build_matrix(self) -> None:
        # 1. Place finder patterns
        self._place_finder(0, 0)
        self._place_finder(self.size - 7, 0)
        self._place_finder(0, self.size - 7)

        # 2. Timing patterns
        for i in range(8, self.size - 8):
            val = (i % 2) == 0
            if self.modules[6][i] is None:
                self.modules[6][i] = val
            if self.modules[i][6] is None:
                self.modules[i][6] = val

        # 3. Alignment pattern
        r, c = self.align_pos[1], self.align_pos[1]
        for dr in range(-2, 3):
            for dc in range(-2, 3):
                is_edge = abs(dr) == 2 or abs(dc) == 2 or (dr == 0 and dc == 0)
                self.modules[r + dr][c + dc] = is_edge

        # Dark module
        self.modules[4 * self.version + 9][8] = True

        # 4. Reserve format info areas
        for i in range(9):
            if self.modules[8][i] is None:
                self.modules[8][i] = False
            if self.modules[i][8] is None:
                self.modules[i][8] = False
        for i in range(self.size - 8, self.size):
            if self.modules[8][i] is None:
                self.modules[8][i] = False
            if self.modules[i][8] is None:
                self.modules[i][8] = False

        # 5. Pack data bits
        data_bits: list[int] = []
        # Mode: 0100 (Byte mode)
        data_bits.extend([0, 1, 0, 0])
        # Count (8 bits for V1-V9)
        char_count = len(self.raw_data)
        for i in range(7, -1, -1):
            data_bits.append((char_count >> i) & 1)
        # Data bytes
        for b in self.raw_data:
            for i in range(7, -1, -1):
                data_bits.append((b >> i) & 1)

        # Terminator
        for _ in range(min(4, self.data_codewords * 8 - len(data_bits))):
            data_bits.append(0)
        # Pad to multiple of 8
        while len(data_bits) % 8 != 0:
            data_bits.append(0)

        # Pad bytes 0xEC (236), 0x11 (17)
        data_bytes = []
        for i in range(0, len(data_bits), 8):
            byte_val = 0
            for j in range(8):
                byte_val = (byte_val << 1) | data_bits[i + j]
            data_bytes.append(byte_val)

        pad_bytes = [0xEC, 0x11]
        pad_idx = 0
        while len(data_bytes) < self.data_codewords:
            data_bytes.append(pad_bytes[pad_idx % 2])
            pad_idx += 1

        # Compute Reed-Solomon EC
        ec_bytes = _rs_encode(data_bytes, self.ec_codewords)
        final_bytes = data_bytes + ec_bytes

        # Convert to bitstream
        final_bits: list[int] = []
        for b in final_bytes:
            for i in range(7, -1, -1):
                final_bits.append((b >> i) & 1)

        # 6. Place data modules along 2-module columns with Mask Pattern 0: (r + c) % 2 == 0
        bit_idx = 0
        c_col = self.size - 1
        upward = True
        while c_col > 0:
            if c_col == 6:  # Skip vertical timing pattern column
                c_col -= 1
            rows = range(self.size - 1, -1, -1) if upward else range(self.size)
            for r_row in rows:
                for col_offset in (0, 1):
                    target_c = c_col - col_offset
                    if self.modules[r_row][target_c] is None:
                        val = final_bits[bit_idx] if bit_idx < len(final_bits) else 0
                        bit_idx += 1
                        # Apply Mask 0: flip if (r + c) % 2 == 0
                        if (r_row + target_c) % 2 == 0:
                            val ^= 1
                        self.modules[r_row][target_c] = bool(val)
            c_col -= 2
            upward = not upward

        # 7. Apply Format Information for EC Level M (00) and Mask 0 (000)
        # Format string with BCH (15, 5) code: 0x5412 XOR 0x0000 = 0x5412 (0101010000010010 in 15 bits)
        format_bits = [1, 0, 1, 0, 1, 0, 0, 0, 0, 0, 1, 0, 0, 1, 0]
        # Top-left format placement
        for i in range(6):
            self.modules[8][i] = bool(format_bits[i])
        self.modules[8][7] = bool(format_bits[6])
        self.modules[8][8] = bool(format_bits[7])
        self.modules[7][8] = bool(format_bits[8])
        for i in range(6):
            self.modules[5 - i][8] = bool(format_bits[9 + i])

        # Bottom-left / top-right format placement
        for i in range(7):
            self.modules[self.size - 1 - i][8] = bool(format_bits[i])
        for i in range(8):
            self.modules[8][self.size - 8 + i] = bool(format_bits[7 + i])

    def _place_finder(self, start_r: int, start_c: int) -> None:
        for dr in range(7):
            for dc in range(7):
                is_black = (
                    dr == 0 or dr == 6 or dc == 0 or dc == 6 or (2 <= dr <= 4 and 2 <= dc <= 4)
                )
                self.modules[start_r + dr][start_c + dc] = is_black

        # Separator (white border)
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r = start_r + dr
                c = start_c + dc
                if 0 <= r < self.size and 0 <= c < self.size:
                    if self.modules[r][c] is None:
                        self.modules[r][c] = False

    def to_svg(self, quiet_zone: int = 4, scale: int = 4) -> str:
        """Renders the matrix into a pure SVG string."""
        total_dim = (self.size + quiet_zone * 2) * scale
        rects: list[str] = []
        for r in range(self.size):
            for c in range(self.size):
                if self.modules[r][c]:
                    x = (c + quiet_zone) * scale
                    y = (r + quiet_zone) * scale
                    rects.append(
                        f'<rect x="{x}" y="{y}" width="{scale}" height="{scale}" fill="#000" />'
                    )

        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total_dim} {total_dim}" '
            f'width="{total_dim}px" height="{total_dim}px" shape-rendering="crispEdges">\n'
            f'  <rect width="100%" height="100%" fill="#fff" />\n'
            f"  {''.join(rects)}\n"
            f"</svg>"
        )


def generate_qr_svg(data_str: str, scale: int = 3) -> str:
    """Public helper generating an SVG QR code for an opaque token."""
    qr = PureQRCode(data_str)
    return qr.to_svg(quiet_zone=2, scale=scale)


# =============================================================================
# Print-Ready Label HTML Layout Renderer
# =============================================================================
def render_label_html(
    sample_number: str,
    inward_number: str,
    sample_name: str,
    customer_name: str,
    received_date: str,
    qr_token: str,
    format_code: str = "THERMAL_50X25",
    is_reprint: bool = False,
    reprint_reason: str | None = None,
    print_count: int = 1,
) -> str:
    """Assembles a pixel-perfect, CSS-paged HTML printable sticker for thermal rolls or A4 sheets."""
    barcode_svg = generate_code128_svg(sample_number, height=32, module_width=1.0, show_text=False)
    qr_svg = generate_qr_svg(qr_token, scale=2)

    safe_sample = html.escape(sample_number)
    safe_inward = html.escape(inward_number)
    safe_name = html.escape(sample_name[:36])
    safe_cust = html.escape(customer_name[:30])
    safe_date = html.escape(received_date[:10])

    badge = ""
    if is_reprint:
        safe_reason = html.escape(reprint_reason or "Reprint")
        badge = (
            f'<span style="background:#fee2e2;color:#991b1b;border:1px solid #f87171;'
            f'font-size:7px;padding:1px 3px;border-radius:2px;font-weight:bold;">'
            f"REPRINT #{print_count} ({safe_reason[:20]})</span>"
        )

    if format_code == "THERMAL_50X25":
        # 50mm x 25mm Thermal Roll Layout
        return f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<style>
  @page {{ size: 50mm 25mm; margin: 0; }}
  body {{ margin: 0; padding: 2mm; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; background: #fff; color: #000; }}
  .sticker {{ width: 46mm; height: 21mm; overflow: hidden; display: flex; flex-direction: column; justify-content: space-between; }}
  .top-row {{ display: flex; justify-content: space-between; align-items: flex-start; }}
  .sample-code {{ font-size: 11px; font-weight: 900; font-family: monospace; letter-spacing: -0.5px; }}
  .inward-no {{ font-size: 8px; color: #374151; font-weight: 600; }}
  .meta {{ font-size: 7.5px; line-height: 1.1; font-weight: 500; color: #1f2937; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
  .bottom-row {{ display: flex; align-items: flex-end; justify-content: space-between; gap: 4px; }}
  .barcode-wrap {{ flex: 1; height: 20px; overflow: hidden; }}
  .qr-wrap {{ width: 22px; height: 22px; flex-shrink: 0; }}
</style>
</head>
<body>
  <div class="sticker">
    <div class="top-row">
      <div>
        <div class="sample-code">{safe_sample}</div>
        <div class="inward-no">{safe_inward} | {safe_date}</div>
      </div>
      <div>{badge}</div>
    </div>
    <div class="meta">{safe_name}</div>
    <div class="meta" style="color:#4b5563;">{safe_cust}</div>
    <div class="bottom-row">
      <div class="barcode-wrap">{barcode_svg}</div>
      <div class="qr-wrap">{qr_svg}</div>
    </div>
  </div>
</body>
</html>"""

    elif format_code == "THERMAL_100X50":
        # 100mm x 50mm Large Format Thermal Specimen Label
        return f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<style>
  @page {{ size: 100mm 50mm; margin: 0; }}
  body {{ margin: 0; padding: 3mm; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; background: #fff; color: #000; }}
  .sticker {{ width: 94mm; height: 44mm; overflow: hidden; display: flex; flex-direction: column; justify-content: space-between; border: 1px dashed #d1d5db; padding: 2mm; box-sizing: border-box; }}
  .hdr {{ display: flex; justify-content: space-between; border-bottom: 1.5px solid #000; padding-bottom: 2px; }}
  .title {{ font-size: 14px; font-weight: 900; font-family: monospace; }}
  .body-content {{ display: flex; gap: 8px; margin: 4px 0; }}
  .info {{ flex: 1; font-size: 9px; line-height: 1.3; }}
  .qr-box {{ width: 44px; height: 44px; flex-shrink: 0; }}
  .barcode-box {{ height: 28px; width: 100%; }}
</style>
</head>
<body>
  <div class="sticker">
    <div class="hdr">
      <div>
        <span class="title">{safe_sample}</span>
        <span style="font-size:10px;margin-left:8px;color:#4b5563;">({safe_inward})</span>
      </div>
      <div>{badge}</div>
    </div>
    <div class="body-content">
      <div class="info">
        <div><strong>Material:</strong> {safe_name}</div>
        <div><strong>Client:</strong> {safe_cust}</div>
        <div><strong>Date Inward:</strong> {safe_date}</div>
        <div style="font-size:7.5px;color:#6b7280;margin-top:2px;">Scan QR token for chain of custody & test parameters</div>
      </div>
      <div class="qr-box">{qr_svg}</div>
    </div>
    <div class="barcode-box">{barcode_svg}</div>
  </div>
</body>
</html>"""

    else:
        # A4_SHEET_GRID_24 (70mm x 37mm Sticker Cell)
        return f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<style>
  body {{ margin: 0; padding: 2mm; font-family: sans-serif; }}
  .label-cell {{ width: 68mm; height: 35mm; padding: 2mm; box-sizing: border-box; border: 1px solid #e5e7eb; display: flex; flex-direction: column; justify-content: space-between; }}
  .sample-code {{ font-size: 11px; font-weight: bold; font-family: monospace; }}
</style>
</head>
<body>
  <div class="label-cell">
    <div style="display:flex;justify-content:space-between;">
      <span class="sample-code">{safe_sample}</span>
      <span style="font-size:8px;">{safe_date}</span>
    </div>
    <div style="font-size:8px;">{safe_name} | {safe_cust}</div>
    <div style="display:flex;align-items:center;gap:4px;">
      <div style="flex:1;">{barcode_svg}</div>
      <div style="width:24px;height:24px;">{qr_svg}</div>
    </div>
  </div>
</body>
</html>"""
