"""엑셀 두 파일에서 달라진 칸만 보여 준다(값, 수식, 채움색, 글자색).

사용: python 도구/비교.py 전파일.xlsx 후파일.xlsx [--최대 줄수]
예: 원본 양식과 결과 파일을 비교해 실무가 바꾼 곳만 확인
"""
import sys

import openpyxl


def rgb_of(color_obj):
    try:
        if color_obj is not None and color_obj.type == "rgb":
            return color_obj.rgb
    except Exception:
        pass
    return None


def snapshot(ws):
    cells = {}
    for row in ws.iter_rows():
        for c in row:
            fill = rgb_of(c.fill.fgColor) if c.fill is not None and c.fill.fill_type == "solid" else None
            font = rgb_of(c.font.color) if c.font is not None else None
            if c.value is None and fill is None:
                continue
            cells[c.coordinate] = (c.value, fill, font)
    return cells


def main():
    args = sys.argv[1:]
    max_lines = 300
    if "--최대" in args:
        i = args.index("--최대")
        max_lines = int(args[i + 1])
        del args[i:i + 2]
    if len(args) != 2:
        print(__doc__)
        return
    a = openpyxl.load_workbook(args[0])
    b = openpyxl.load_workbook(args[1])
    out = []
    only_a = set(a.sheetnames) - set(b.sheetnames)
    only_b = set(b.sheetnames) - set(a.sheetnames)
    if only_a:
        out.append(f"[후파일에 없는 시트] {sorted(only_a)}")
    if only_b:
        out.append(f"[새로 생긴 시트] {sorted(only_b)}")
    for name in [n for n in a.sheetnames if n in b.sheetnames]:
        sa, sb = snapshot(a[name]), snapshot(b[name])
        for coord in sorted(set(sa) | set(sb), key=lambda k: (openpyxl.utils.cell.coordinate_from_string(k)[1], k)):
            va, vb = sa.get(coord, (None, None, None)), sb.get(coord, (None, None, None))
            if va == vb:
                continue
            parts = []
            if va[0] != vb[0]:
                parts.append(f"값 {va[0]!r} → {vb[0]!r}")
            if va[1] != vb[1]:
                parts.append(f"채움 {va[1]} → {vb[1]}")
            if va[2] != vb[2]:
                parts.append(f"글자색 {va[2]} → {vb[2]}")
            out.append(f"{name}!{coord}: " + ", ".join(parts))
    print(f"달라진 곳 {len([o for o in out if '!' in o])}개")
    for s in out[:max_lines]:
        print(s)
    if len(out) > max_lines:
        print(f"... ({len(out) - max_lines}줄 더 있음)")


if __name__ == "__main__":
    main()
