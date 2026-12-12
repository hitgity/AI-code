"""파일 내용을 짧은 글자로 보여 준다(토큰 절약용).

사용: python 도구/보기.py 파일 [시트이름] [범위 예: A1:H40] [--최대 줄수]
- 엑셀(.xlsx/.xlsm): 값이 있는 칸과 색칠된 빈칸만 "칸=값 [색]"으로 출력
- PPT(.pptx): 장마다 글자와 표
- 워드(.docx): 문단과 표
- PDF: 글자층이 있으면 글자, 없으면(손글씨·스캔) 이미지로 보라고 안내
- 그 밖의 글자 파일: 그대로
"""
import os
import sys

RED_HINTS = ("FF0000", "C00000", "FF3300", "E60000")


def color_label(rgb):
    if not rgb or not isinstance(rgb, str):
        return None
    rgb = rgb.upper()
    if rgb in ("00000000", "FFFFFFFF", "FF000000"):
        return None
    if any(rgb.endswith(h) for h in RED_HINTS):
        return f"빨강 {rgb}"
    return rgb


def rgb_of(color_obj):
    try:
        if color_obj is not None and color_obj.type == "rgb":
            return color_obj.rgb
    except Exception:
        pass
    return None


def show_xlsx(path, sheet=None, rng=None, out=print):
    import openpyxl
    wb = openpyxl.load_workbook(path)  # 수식은 수식 그대로 보여 준다
    names = [sheet] if sheet else wb.sheetnames
    for name in names:
        ws = wb[name]
        out(f"## 시트: {name} (범위 {ws.dimensions})")
        rows = ws[rng] if rng else ws.iter_rows()
        if rng and not isinstance(rows[0], tuple):
            rows = (rows,)
        for row in rows:
            for c in row:
                fill = None
                if c.fill is not None and c.fill.fill_type == "solid":
                    fill = color_label(rgb_of(c.fill.fgColor))
                font = color_label(rgb_of(c.font.color)) if c.font is not None else None
                if c.value is None and not fill:
                    continue
                mark = ""
                if fill:
                    mark += f" [채움 {fill}]"
                if font:
                    mark += f" [글자 {font}]"
                val = "(빈칸)" if c.value is None else repr(c.value)
                out(f"{c.coordinate}={val}{mark}")


def show_pptx(path, out=print):
    from pptx import Presentation
    prs = Presentation(path)
    for i, slide in enumerate(prs.slides, 1):
        out(f"## {i}장")
        for shape in slide.shapes:
            if shape.has_text_frame:
                text = shape.text_frame.text.strip()
                if text:
                    out(text)
            if getattr(shape, "has_table", False) and shape.has_table:
                for r in shape.table.rows:
                    out(" | ".join(cell.text.strip() for cell in r.cells))


def show_docx(path, out=print):
    import docx
    d = docx.Document(path)
    for p in d.paragraphs:
        if p.text.strip():
            out(p.text)
    for t_i, t in enumerate(d.tables, 1):
        out(f"## 표 {t_i}")
        for r in t.rows:
            out(" | ".join(c.text.strip() for c in r.cells))


def show_pdf(path, out=print):
    from pypdf import PdfReader
    reader = PdfReader(path)
    empty = []
    for i, page in enumerate(reader.pages, 1):
        text = (page.extract_text() or "").strip()
        if text:
            out(f"## {i}쪽")
            out(text)
        else:
            empty.append(i)
    if empty:
        out(f"[글자 없음: {empty}쪽 — 손글씨·스캔본이면 Read 도구로 그 쪽을 이미지로 보세요]")


def main():
    args = [a for a in sys.argv[1:]]
    max_lines = 400
    if "--최대" in args:
        i = args.index("--최대")
        max_lines = int(args[i + 1])
        del args[i:i + 2]
    if not args:
        print(__doc__)
        return
    path = args[0]
    sheet = args[1] if len(args) > 1 else None
    rng = args[2] if len(args) > 2 else None

    lines = []

    def out(s):
        lines.append(str(s))

    ext = os.path.splitext(path)[1].lower()
    if ext in (".xlsx", ".xlsm"):
        show_xlsx(path, sheet, rng, out)
    elif ext == ".pptx":
        show_pptx(path, out)
    elif ext == ".docx":
        show_docx(path, out)
    elif ext == ".pdf":
        show_pdf(path, out)
    else:
        with open(path, encoding="utf-8", errors="replace") as f:
            lines.extend(f.read().splitlines())

    for s in lines[:max_lines]:
        print(s)
    if len(lines) > max_lines:
        print(f"... ({len(lines) - max_lines}줄 더 있음. 시트·범위를 지정하거나 --최대 숫자로 늘리세요)")


if __name__ == "__main__":
    main()
