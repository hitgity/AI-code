"""업무카드의 표를 읽어 '아웃바운드 프로세스 지도' HTML을 만든다. AI를 쓰지 않는다.
카드를 고치면 이 스크립트를 다시 돌리기만 하면 지도도 맞춰진다(현황판을 만들 때 같이 돈다).

읽는 것: 업무카드/아웃바운드_흐름.md(13단계 표, 갈래), 업무카드/특이사항.md(단계별·선사별·나라별·항공 표)
쓰는 것: 작업물/프로세스지도.html
사용: python 도구/프로세스지도.py
"""
import datetime as dt
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.environ.get("AI_OFFICE_WORK") or os.path.join(ROOT, "작업물")
CARDS = os.path.join(ROOT, "업무카드")
TEMPLATE = os.path.join(ROOT, "양식", "프로세스지도.html")
PHASES = [("준비", range(1, 5)), ("이사일", range(5, 7)), ("서류", range(7, 10)), ("마무리", range(10, 14))]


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
    return rows[0], rows[1:] if rows else ([], [])


def clean(s):
    return re.sub(r"\*\*(.+?)\*\*", r"\1", re.sub(r"`([^`]*)`", r"\1", s or ""))


def step_numbers(cell):
    """'2', '8·11', '2~4', '전체' → 단계 번호 목록(없으면 빈 목록)."""
    nums = set()
    for a, b in re.findall(r"(\d+)\s*[~\-]\s*(\d+)", cell):
        nums.update(range(int(a), int(b) + 1))
    nums.update(int(n) for n in re.findall(r"\d+", cell))
    return sorted(n for n in nums if 1 <= n <= 13)


def build():
    flow = read("아웃바운드_흐름.md")
    head, rows = table(section(flow, "13단계"))
    steps = []
    for r in rows:
        if len(r) < 6 or not r[0].isdigit():
            continue
        n = int(r[0])
        phase = next(p for p, rng in PHASES if n in rng)
        steps.append({"n": n, "name": clean(r[1]), "needs": clean(r[2]), "where": clean(r[3]),
                      "ai": clean(r[4]), "approve": clean(r[5]), "card": clean(r[6]) if len(r) > 6 else "",
                      "phase": phase, "ex": []})
    by_n = {s["n"]: s for s in steps}
    branches = [clean(l.strip()[2:]) for l in section(flow, "갈래").splitlines() if l.strip().startswith("- ")]

    special = read("특이사항.md")
    groups = []
    for title, kind in (("단계별 예외", "단계"), ("선사·포워더별", "선사"), ("나라별", "나라"), ("항공", "항공")):
        h, rs = table(section(special, title))
        if not h:
            continue
        idx = {name: i for i, name in enumerate(h)}
        items = []
        for r in rs:
            r = r + [""] * (len(h) - len(r))
            get = lambda k: clean(r[idx[k]]) if k in idx else ""
            item = {"kind": kind, "who": get("나라") or get("대상") or get("경우") or "항공",
                    "partner": get("파트너"), "text": get("이렇게 한다") or get("특이사항"),
                    "when": get("경우") if kind != "단계" else "", "src": get("출처"),
                    "steps": step_numbers(get("단계"))}
            if kind == "단계":
                item["who"] = get("경우")
            items.append(item)
            for n in item["steps"]:
                if n in by_n:
                    by_n[n]["ex"].append({"kind": kind, "who": item["who"], "text": item["text"]})
        groups.append({"title": title, "kind": kind, "items": items})

    todo = [clean(l.strip()[2:]) for l in section(special, "확인 필요").splitlines() if l.strip().startswith("- ")]
    data = {"todo": todo, "updated": dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
            "phases": [p for p, _ in PHASES], "steps": steps, "branches": branches, "groups": groups,
            "chain": clean(re.search(r"서류 줄은[^\n]*", flow).group(0)) if re.search(r"서류 줄은[^\n]*", flow) else ""}
    html = open(TEMPLATE, encoding="utf-8").read()
    html = html.replace("/*DATA*/null", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"), 1)
    os.makedirs(WORK, exist_ok=True)
    out = os.path.join(WORK, "프로세스지도.html")
    with open(out, "w", encoding="utf-8") as f:
        f.write(html)
    return out, data


if __name__ == "__main__":
    path, d = build()
    ex = sum(len(s["ex"]) for s in d["steps"])
    print(path)
    print(f"단계 {len(d['steps'])}개, 단계에 붙은 예외 {ex}개, 특이사항 묶음 {[(g['title'], len(g['items'])) for g in d['groups']]}")
