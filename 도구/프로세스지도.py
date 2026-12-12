"""업무카드의 표를 읽어 '아웃바운드 프로세스 지도' HTML을 만든다. AI를 쓰지 않는다.
카드를 고치면 이 스크립트를 다시 돌리기만 하면 지도도 맞춰진다(현황판을 만들 때 같이 돈다).

읽는 것: 업무카드/아웃바운드_흐름.md(15개 업무 표, 계약 종류·계약별 차이, 갈래), 업무카드/특이사항.md(단계별·계약별·선사별·나라별·항공 표, 확인 필요)
쓰는 것: 작업물/프로세스지도.html
사용: python 도구/프로세스지도.py
현황판(도구/현황판.py)도 load_flow()로 같은 내용을 읽는다.
"""
import datetime as dt
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.environ.get("AI_OFFICE_WORK") or os.path.join(ROOT, "작업물")
CARDS = os.path.join(ROOT, "업무카드")
TEMPLATE = os.path.join(ROOT, "양식", "프로세스지도.html")


def read(name):
    p = os.path.join(CARDS, name)
    return open(p, encoding="utf-8").read() if os.path.isfile(p) else ""


def section(text, title):
    m = re.search(r"^## " + re.escape(title) + r".*?$(.*?)(?=^## |\Z)", text, re.M | re.S)
    return re.sub(r"<!--.*?-->", "", m.group(1), flags=re.S).strip() if m else ""


def table(block):
    rows = []
    for line in block.splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if all(set(c) <= {"-", ":", " "} for c in cells):
            continue
        rows.append(cells)
    return (rows[0], rows[1:]) if rows else ([], [])


def clean(s):
    return re.sub(r"\*\*(.+?)\*\*", r"\1", re.sub(r"`([^`]*)`", r"\1", s or ""))


def step_numbers(cell, last):
    """'2', '8·11', '3~12' → 단계 번호 목록(없으면 빈 목록)."""
    nums = set()
    for a, b in re.findall(r"(\d+)\s*[~\-]\s*(\d+)", cell):
        nums.update(range(int(a), int(b) + 1))
    nums.update(int(n) for n in re.findall(r"\d+", cell))
    return sorted(n for n in nums if 1 <= n <= last)


def load_flow():
    """흐름 카드와 특이사항 카드를 읽어 단계·묶음·예외를 돌려준다."""
    flow = read("아웃바운드_흐름.md")
    head, rows = table(section(flow, "15개 업무"))
    col = {h: i for i, h in enumerate(head)}

    def get(r, name):
        i = col.get(name)
        return clean(r[i]) if i is not None and i < len(r) else ""

    steps, phases = [], []
    for r in rows:
        if not r or not r[0].isdigit():
            continue
        phase = get(r, "묶음") or "기타"
        if phase not in phases:
            phases.append(phase)
        steps.append({"n": int(r[0]), "name": get(r, "업무"), "short": get(r, "약칭") or get(r, "업무"),
                      "phase": phase, "needs": get(r, "먼저 끝나야 할 것"), "where": get(r, "쓰는 곳"),
                      "ai": get(r, "AI가 하는 일"), "approve": get(r, "대표 승인"), "rule": get(r, "마감 기준"),
                      "card": get(r, "카드"), "ex": []})
    last = max((s["n"] for s in steps), default=0)
    by_n = {s["n"]: s for s in steps}
    branches = [clean(l.strip()[2:]) for l in section(flow, "갈래").splitlines() if l.strip().startswith("- ")]
    chain = next((clean(l.strip()[2:]) for l in section(flow, "순서는 건마다 다르다").splitlines()
                  if "Check BL" in l), "")

    # 계약 종류(체크리스트가 계약마다 한 장): 번호·순서는 같고 다른 업무만 따로
    contracts = []
    h, rs = table(section(flow, "계약 종류"))
    ci = {name: i for i, name in enumerate(h)}
    for r in rs:
        r = r + [""] * (len(h) - len(r))
        g = lambda k: clean(r[ci[k]]) if k in ci else ""
        if g("계약"):
            contracts.append({"name": g("계약"), "title": g("체크리스트 제목") or g("계약"),
                              "keys": [k.strip() for k in g("알아보는 말").split(",") if k.strip()], "diff": {}})
    h, rs = table(section(flow, "계약별 업무 차이"))
    di = {name: i for i, name in enumerate(h)}
    for r in rs:
        r = r + [""] * (len(h) - len(r))
        g = lambda k: clean(r[di[k]]) if k in di else ""
        c = next((c for c in contracts if c["name"] == g("계약")), None)
        if c and g("#").isdigit():
            c["diff"][int(g("#"))] = {"name": g("업무"), "short": g("약칭"), "optional": g("필수") == "선택", "ai": g("AI가 하는 일")}

    special = read("특이사항.md")
    groups = []
    for title, kind in (("단계별 예외", "단계"), ("계약별", "계약"), ("선사·포워더별", "선사"), ("나라별", "나라"), ("항공", "항공")):
        h, rs = table(section(special, title))
        if not h:
            continue
        idx = {name: i for i, name in enumerate(h)}
        items = []
        for r in rs:
            r = r + [""] * (len(h) - len(r))
            g = lambda k: clean(r[idx[k]]) if k in idx else ""
            who = g("경우") if kind == "단계" else (g("나라") or g("대상") or g("계약") or "항공")
            item = {"kind": kind, "who": who, "partner": g("파트너"), "text": g("이렇게 한다") or g("특이사항"),
                    "src": g("출처"), "steps": step_numbers(g("단계"), last)}
            items.append(item)
            for n in item["steps"]:
                if n in by_n:
                    by_n[n]["ex"].append({"kind": kind, "who": who, "text": item["text"]})
        groups.append({"title": title, "kind": kind, "items": items})
    todo = [clean(l.strip()[2:]) for l in section(special, "확인 필요").splitlines() if l.strip().startswith("- ")]
    return {"steps": steps, "phases": phases, "branches": branches, "groups": groups, "todo": todo, "chain": chain,
            "contracts": contracts}


def render():
    """지도 HTML 글(파일로 쓰지 않음). 현황판이 이걸 안에 넣어 두어, 현황판 파일 하나만 있어도 지도가 열린다."""
    data = load_flow()
    data["updated"] = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    html = open(TEMPLATE, encoding="utf-8").read()
    return html.replace("/*DATA*/null", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"), 1), data


def build():
    html, data = render()
    os.makedirs(WORK, exist_ok=True)
    out = os.path.join(WORK, "프로세스지도.html")
    with open(out, "w", encoding="utf-8") as f:
        f.write(html)
    return out, data


if __name__ == "__main__":
    path, d = build()
    ex = sum(len(s["ex"]) for s in d["steps"])
    print(path)
    print(f"업무 {len(d['steps'])}개, 묶음 {d['phases']}, 업무에 붙은 예외 {ex}개, "
          f"특이사항 {[(g['title'], len(g['items'])) for g in d['groups']]}")
