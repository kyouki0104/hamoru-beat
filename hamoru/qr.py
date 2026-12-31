"""QR コード（v2.5・DEVLOG #98）：版 3〜5・誤り訂正 L だけの小さな実装（106 バイトまで）。スマホで開くアドレス用。"""

from __future__ import annotations

VERSIONS = ((29, 55, 15), (33, 80, 20), (37, 108, 26))  # 一辺・データ・誤り訂正（どれも 1 ブロック）

_EXP, _LOG = [0] * 512, [0] * 256
_x = 1
for _i in range(255):
    _EXP[_i], _LOG[_x] = _x, _i
    _x = _x << 1 ^ (0x11D if _x & 0x80 else 0)
for _i in range(255, 512):
    _EXP[_i] = _EXP[_i - 255]


def _mul(a: int, b: int) -> int:
    return _EXP[_LOG[a] + _LOG[b]] if a and b else 0


def _ecc(data: list[int], ECC: int) -> list[int]:
    gen = [1]
    for i in range(ECC):
        gen = [a ^ _mul(b, _EXP[i]) for a, b in zip([*gen, 0], [0, *gen])]
    rem = [*data, *[0] * ECC]
    for i in range(len(data)):
        if rem[i]:
            k = rem[i]
            for j, g in enumerate(gen):
                rem[i + j] ^= _mul(g, k)
    return rem[-ECC:]


def matrix(text: str) -> list[list[bool]]:
    raw = text.encode()
    fit = next((v for v in VERSIONS if len(raw) <= v[1] - 2), None)
    if not fit:
        raise ValueError("QR コードに入りません")
    SIZE, DATA, ECC = fit
    bits = f"0100{len(raw):08b}" + "".join(f"{b:08b}" for b in raw) + "0000"
    bits += "0" * (-len(bits) % 8)
    data = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)][:DATA]
    data += [0xEC, 0x11][: DATA - len(data)] if DATA - len(data) < 2 else [0xEC, 0x11] * ((DATA - len(data)) // 2) + [0xEC] * ((DATA - len(data)) % 2)
    stream = "".join(f"{b:08b}" for b in data + _ecc(data, ECC)) + "0" * 7

    m: list[list[bool | None]] = [[None] * SIZE for _ in range(SIZE)]
    for r0, c0 in ((0, 0), (0, SIZE - 7), (SIZE - 7, 0)):  # 角の目印と、そのまわりの余白
        for r in range(-1, 8):
            for c in range(-1, 8):
                if 0 <= r0 + r < SIZE and 0 <= c0 + c < SIZE:
                    d = max(abs(r - 3), abs(c - 3))
                    m[r0 + r][c0 + c] = d in (0, 1, 3)
    for r in range(-2, 3):
        for c in range(-2, 3):
            m[SIZE - 7 + r][SIZE - 7 + c] = max(abs(r), abs(c)) != 1
    for i in range(8, SIZE - 8):
        m[6][i] = m[i][6] = i % 2 == 0
    fmt = 0b01 << 3  # L・マスク 0
    rem = fmt << 10
    for i in range(14, 9, -1):
        if rem >> i & 1:
            rem ^= 0x537 << (i - 10)
    f = (fmt << 10 | rem) ^ 0x5412
    bit = [bool(f >> i & 1) for i in range(15)]
    for i in range(15):
        a = i if i < 6 else i + 1 if i < 8 else SIZE - 15 + i
        m[a][8] = bit[i]
        b = SIZE - 1 - i if i < 8 else 7 if i == 8 else 14 - i
        m[8][b] = bit[i]
    m[SIZE - 8][8] = True

    k, up, c = 0, True, SIZE - 1
    while c > 0:
        if c == 6:
            c -= 1
        for r in range(SIZE - 1, -1, -1) if up else range(SIZE):
            for cc in (c, c - 1):
                if m[r][cc] is None:
                    m[r][cc] = (stream[k] == "1") ^ ((r + cc) % 2 == 0)
                    k += 1
        up, c = not up, c - 2
    return m  # type: ignore[return-value]


def svg(text: str) -> str:
    m = matrix(text)
    d = "".join(f"M{c + 4} {r + 4}h1v1h-1z" for r, row in enumerate(m) for c, v in enumerate(row) if v)
    n = len(m) + 8
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {n} {n}" shape-rendering="crispEdges">'
            f'<path fill="#fff" d="M0 0h{n}v{n}H0z"/><path d="{d}"/></svg>')
