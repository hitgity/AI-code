"""작업판 파일들을 읽어 '사무실 현황판' HTML을 만든다. AI를 쓰지 않으므로 토큰이 들지 않는다.

사용
  python 도구/현황판.py            → 작업물/현황판.html 생성
  python 도구/현황판.py --예시     → 가짜 자료로 작업물/현황판_예시.html 생성(화면 확인용)
  python 도구/현황판.py --hook     → Claude Code 훅에서 부름: 표준입력의 이벤트를 활동 기록에 남기고 다시 생성

읽는 것: 작업물/MMDD-N/작업판.md, 작업물/건/*.md, 작업물/활동.jsonl
쓰는 것: 작업물/현황판.html, 작업물/활동.jsonl (모두 GitHub에 안 올라감)
"""
import datetime as dt
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.environ.get("AI_OFFICE_WORK") or os.path.join(ROOT, "작업물")
TEMPLATE = os.path.join(ROOT, "양식", "현황판.html")
LOG = os.path.join(WORK, "활동.jsonl")
KST = dt.timezone(dt.timedelta(hours=9))

STAGES = ["접수", "자료정리", "실무", "검토", "승인대기", "완료"]
ROLES = ("lead", "reader", "worker", "reviewer", "operator")
ROLE_WORDS = {"reviewer": ("reviewer", "검토"), "reader": ("reader", "자료"), "operator": ("operator", "조작"),
              "worker": ("worker", "실무"), "lead": ("lead", "팀장")}
DEFAULT_PEOPLE = {"lead": [{"이름": "팀장", "직함": "팀장", "색": "#2b4c7e"}],
                  "reader": [{"이름": "자료정리", "직함": "자료정리", "색": "#1f8a7a"}],
                  "worker": [{"이름": "실무1", "직함": "실무", "색": "#d38a22"}, {"이름": "실무2", "직함": "실무", "색": "#c47a14"}],
                  "reviewer": [{"이름": "검토", "직함": "검토", "색": "#7b4b94"}],
                  "operator": [{"이름": "조작", "직함": "조작", "색": "#4f6d7a"}]}


def load_people():
    """직원.json(이름·직함·색). 없거나 깨졌으면 역할 이름을 그대로 쓴다."""
    try:
        data = json.load(open(os.path.join(ROOT, "직원.json"), encoding="utf-8"))
        return {k: (data.get(k) or DEFAULT_PEOPLE[k]) for k in ROLES}
    except Exception:
        return DEFAULT_PEOPLE


PEOPLE = load_people()


def display_name(role):
    """활동 기록 등에 쓰는 이름(실무는 두 사람 이름을 함께)."""
    return "·".join(p["이름"] for p in PEOPLE.get(role, [])) or role


def now():
    return dt.datetime.now(KST)


def role_of(text):
    """'worker', '실무', '준용'처럼 역할 이름·직원 이름이 든 글에서 역할을 찾는다."""
    t = (text or "").lower()
    for role, people in PEOPLE.items():
        if any(p["이름"] and p["이름"] in (text or "") for p in people):
            return role
    for role in ("reviewer", "reader", "operator", "worker"):
        if any(w in t for w in ROLE_WORDS[role]):
            return role
    return None


# ---------- 작업판 읽기 ----------
def section(text, title):
    m = re.search(r"^## " + re.escape(title) + r".*?$(.*?)(?=^## |\Z)", text, re.M | re.S)
    if not m:
        return ""
    return re.sub(r"<!--.*?-->", "", m.group(1), flags=re.S).strip()


def bullets(block):
    return [l.strip()[2:].strip() for l in block.splitlines() if l.strip().startswith("- ")]


def parse_board(path):
    text = open(path, encoding="utf-8").read()
    m = re.search(r"^# \[([^\]]+)\]\s*(.*)$", text, re.M)
    job_id = m.group(1).strip() if m else os.path.basename(os.path.dirname(path))
    title = m.group(2).strip() if m else ""
    cm = re.search(r"^- 건:\s*(.*)$", text, re.M)
    case = cm.group(1).strip() if cm else ""
    if case.startswith("("):
        case = ""
    sm = re.search(r"^- 상태:\s*(.*)$", text, re.M)
    status = sm.group(1).strip() if sm else "진행중"
    if "/" in status or not status:
        status = "진행중"
    rows = []
    for line in section(text, "나눈 일").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 3 and cells[0] not in ("담당", "") and not set(cells[0]) <= {"-"}:
            rows.append({"담당": cells[0], "범위": cells[1], "상태": cells[2]})
    review = section(text, "검토 의견")
    review_items = [l for l in review.splitlines() if re.match(r"\s*\d+\.", l)]
    review_open = [l for l in review_items if "→ 고침" not in l and "대표 확인" not in l]
    rounds = re.findall(r"(\d)차", review)
    checks = bullets(section(text, "확인 필요"))
    changed = bullets(section(text, "바꾼 것"))
    answer = section(text, "대표 답변")

    if status in ("승인대기", "완료", "반려"):
        stage = status
    else:
        stage = "접수"
        for r in rows:
            if "진행" in r["상태"]:
                role = role_of(r["담당"])
                stage = {"reader": "자료정리", "worker": "실무", "reviewer": "검토"}.get(role, stage)
    if review_items and not review_open:
        review_text = f"{max(rounds) if rounds else 1}차 검토 통과"
    elif review_open:
        review_text = f"고칠 점 {len(review_open)}개 남음"
    else:
        review_text = "검토 전"
    return {
        "id": job_id, "title": title, "status": status, "stage": stage, "rows": rows, "case": case,
        "changed": len(changed), "checks": checks, "review": review_text,
        "answer": answer.splitlines()[-1] if answer else "",
        "mtime": dt.datetime.fromtimestamp(os.path.getmtime(path), KST).strftime("%m-%d %H:%M"),
    }


def load_jobs():
    jobs = []
    if not os.path.isdir(WORK):
        return jobs
    for name in sorted(os.listdir(WORK), reverse=True):
        p = os.path.join(WORK, name, "작업판.md")
        if re.match(r"^\d{4}-\d+$", name) and os.path.isfile(p):
            try:
                jobs.append(parse_board(p))
            except Exception as e:  # 한 작업판이 깨져도 나머지는 보여 준다
                jobs.append({"id": name, "title": f"(작업판 읽기 실패: {e})", "status": "진행중",
                             "stage": "접수", "rows": [], "changed": 0, "checks": [],
                             "review": "", "answer": "", "mtime": ""})
    return jobs


# ---------- 아웃바운드 건 (회사 체크리스트 15개 업무) ----------
WEEK = "월화수목금토일"
STATE = {"완료": "done", "진행": "doing", "예정": "todo", "": "todo", "해당없음": "na", "해당 없음": "na", "보류": "hold", "선택": "todo"}
SCHED_KEYS = ("이사", "상차", "서류마감", "반입마감", "ETD", "ETA", "배송")
CASE_TEMPLATE = os.path.join(ROOT, "양식", "건_체크리스트.md")
FIELD_KEYS = ("이름", "포장날짜", "도착 나라", "계약", "운송", "부킹 방식", "선사", "파트너사", "부킹번호(BKG)", "배 이름·항차",
              "선적항 → 도착항(실제 도착지)", "컨테이너", "무게", "BL 종류", "HBL / MBL")
# 나라별 특이사항 표의 '유럽'·'동남아' 줄을 어느 나라에 붙일지
REGIONS = {"유럽": ("폴란드", "독일", "프랑스", "영국", "벨기에", "네덜란드", "이탈리아", "스페인", "체코", "헝가리", "오스트리아",
                  "스위스", "스웨덴", "덴마크", "노르웨이", "핀란드", "포르투갈", "아일랜드", "그리스", "루마니아", "슬로바키아"),
           "동남아": ("베트남", "싱가포르", "태국", "말레이시아", "인도네시아", "필리핀", "캄보디아", "미얀마", "라오스", "브루나이")}


def template_values():
    """양식에 적힌 안내 문구(예: 'FCL / LCL / …')는 값이 아니므로 걸러 내려고 읽어 둔다."""
    try:
        text = open(CASE_TEMPLATE, encoding="utf-8").read()
    except OSError:
        return {}
    return {m.group(1).strip(): m.group(2).strip() for m in re.finditer(r"^- ([^:\n]+):\s*(.*)$", text, re.M)}


TEMPLATE_VALUES = template_values()


def load_flow():
    """업무카드(흐름·특이사항)를 프로세스지도.py와 같은 방법으로 읽는다."""
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("지도", os.path.join(ROOT, "도구", "프로세스지도.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod, mod.load_flow()
    except Exception as e:
        sys.stderr.write(f"흐름 카드 읽기 실패: {e}\n")
        return None, {"steps": [], "phases": []}


def parse_date(text, today):
    """'12/16', '12/16 10:00', '2026-12-16' → (날짜, 'HH:MM' 또는 '')"""
    if not text:
        return None, ""
    t = re.search(r"(\d{1,2}):(\d{2})", text)
    tm = f"{int(t.group(1)):02d}:{t.group(2)}" if t else ""
    try:
        m = re.search(r"(\d{4})[-./](\d{1,2})[-./](\d{1,2})", text)
        if m:
            return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3))), tm
        m = re.search(r"(\d{1,2})\s*/\s*(\d{1,2})", text)
        if m:
            d = dt.date(today.year, int(m.group(1)), int(m.group(2)))
            if (d - today).days < -180:
                d = d.replace(year=today.year + 1)
            elif (d - today).days > 180:
                d = d.replace(year=today.year - 1)
            return d, tm
    except ValueError:
        pass
    return None, ""


def rule_due(rule, sched):
    """흐름 카드의 마감 기준('서류마감', 'ETD 전', 'ETD+1 10:00', 'ETA 후')으로 마감일 계산."""
    m = re.search(r"(서류마감|반입마감|ETD|ETA|이사|상차)\s*([+-]\s*\d+)?", rule or "")
    if not m or m.group(1) not in sched:
        return None, ""
    d, tm = sched[m.group(1)]
    if m.group(2):
        d = d + dt.timedelta(days=int(m.group(2).replace(" ", "")))
        tm = ""
    t = re.search(r"\d{1,2}:\d{2}", rule)
    return d, (t.group(0) if t else tm)


def fmt(d, tm=""):
    return (f"{d.month}/{d.day}({WEEK[d.weekday()]})" + (f" {tm}" if tm else "")) if d else ""


def dday(d, today):
    n = (d - today).days
    return "오늘" if n == 0 else f"D-{n}" if n > 0 else ""


def day_state(d, today):
    return "past" if d < today else "today" if d == today else "future"


def auto_notes(fields, items, flow, contract=""):
    """업무카드 특이사항(나라별·선사별·항공) 중 이 건에 해당하고, 아직 안 끝난 업무에 걸린 것만."""
    country = fields.get("도착 나라", "")
    hay = " ".join(fields.get(k, "") for k in ("부킹 방식", "선사", "파트너사")).upper()
    air = "항공" in fields.get("운송", "")
    pending = {i["n"]: i["short"] for i in items if i["state"] not in ("done", "na", "opt")}
    out = []
    for g in flow.get("groups", []):
        kind = g.get("kind")
        if kind == "단계":
            continue
        for it in g.get("items", []):
            who = it.get("who", "")
            if kind == "계약":
                ok = bool(contract) and who == contract
            elif kind == "나라":
                ok = bool(country) and (who == country or country in REGIONS.get(who, ()))
            elif kind == "선사":
                name = re.sub(r"\(.*?\)", "", who).strip().upper()
                ok = bool(name) and name in hay
            else:
                ok = air
            steps = [n for n in it.get("steps", []) if n in pending]
            if ok and steps:
                out.append({"who": who, "kind": kind, "steps": steps, "text": it.get("text", ""),
                            "step": " · ".join(f"{n} {pending[n]}" for n in steps[:2])})
    out.sort(key=lambda x: x["steps"][0])
    return out


def pick_contract(value, flow):
    """건의 '계약:' 칸 글로 체크리스트 종류를 고른다(흐름 카드 '계약 종류' 표의 알아보는 말). 안 맞으면 첫 줄."""
    cs = flow.get("contracts") or []
    v = (value or "").upper()
    for c in cs:
        if any(k.upper() in v for k in c.get("keys", []) if k):
            return c
    return cs[0] if cs else {"name": "", "title": "유니콘SA 계약(주체) DOOR/FULL UNPACKING 건", "diff": {}}


RANK = {"over": 5, "today": 4, "tomorrow": 3, "soon": 2, "doing": 2, "future": 1, "": 1, "done": 0, "past": 0}


def compute_case(raw, flow, today):
    """raw = {title, fields, sched{이름: 글}, items{번호: {status, due, done, memo}}, notes, requests} → 화면용 자료"""
    f = raw["fields"]
    sched = {}
    for name, text in raw["sched"].items():
        for key in SCHED_KEYS:
            if key in name:
                d, tm = parse_date(text, today)
                if d:
                    sched[key] = (d, tm)
                break
    contract = pick_contract(f.get("계약", ""), flow)
    items = []
    for st in flow["steps"]:
        diff = contract.get("diff", {}).get(st["n"]) or contract.get("diff", {}).get(str(st["n"])) or {}
        if diff:
            st = {**st, "name": diff.get("name") or st["name"], "short": diff.get("short") or st["short"]}
        it = raw["items"].get(st["n"], {})
        status = (it.get("status") or "").strip()
        state = STATE.get(status, "todo")
        if diff.get("optional") and state == "todo":
            state, status = "opt", "선택"
        d, tm = parse_date(it.get("due", ""), today)
        auto = False
        if not d and state not in ("done", "na", "opt"):
            rule = st.get("rule") or ""
            if "포워더 건은" in rule and "포워더" in f.get("부킹 방식", ""):
                rule = ""  # 포워더 건은 인보이스가 언제 올지 몰라 자동 마감을 걸지 않음(흐름 카드 10번)
            d, tm = rule_due(rule, sched)
            auto = bool(d)
        done_d, done_tm = parse_date(it.get("done", ""), today)
        urg = ""
        if d and state not in ("done", "na", "opt"):
            diff = (d - today).days
            urg = "over" if diff < 0 else "today" if diff == 0 else "tomorrow" if diff == 1 else "soon" if diff <= 3 else ""
        items.append({"n": st["n"], "short": st["short"], "name": st["name"], "phase": st["phase"],
                      "state": state, "status": status or "예정", "due": fmt(d, tm), "auto": auto, "urg": urg,
                      "dueKey": d.isoformat() if d else "", "doneKey": done_d.isoformat() if done_d else "",
                      "done": fmt(done_d, done_tm) or it.get("done", ""),
                      "memo": it.get("memo", ""), "gate": st.get("approve", "") not in ("", "-"), "ex": len(st.get("ex", []))})
    by_n = {i["n"]: i for i in items}
    live = [i for i in items if i["state"] not in ("na", "opt")]
    nxt = next((i for i in items if i["state"] in ("todo", "doing", "hold")), None)
    open_due = sorted([i for i in items if i["dueKey"] and i["state"] not in ("done", "na", "opt")], key=lambda i: i["dueKey"])
    pack_d, _ = parse_date(f.get("포장날짜", ""), today)

    # 일정 줄(이사·선박·BL·도착)을 날짜순으로: 타임라인
    tl = []
    if pack_d:
        tl.append({"label": "포장", "key": pack_d.isoformat(), "text": fmt(pack_d), "group": "이사", "state": day_state(pack_d, today)})
    for key, label, group in (("이사", "출고", "이사"), ("상차", "상차", "이사"), ("서류마감", "서류마감", "선박"),
                              ("반입마감", "반입마감", "선박"), ("ETD", "ETD", "선박"), ("ETA", "ETA", "선박"),
                              ("배송", "배송", "도착")):
        if key in sched:
            d, tm = sched[key]
            tl.append({"label": label, "key": d.isoformat(), "text": fmt(d, tm), "group": group, "state": day_state(d, today)})
    for n, label in ((9, "BL체크"), (12, "최종BL"), (13, "배송")):
        it = by_n.get(n)
        if not it or it["state"] in ("na", "opt") or (n == 13 and "배송" in sched):
            continue
        done = it["state"] == "done"
        key = it["doneKey"] if done else it["dueKey"]
        if key:
            tl.append({"label": label, "key": key, "text": it["done"] if done else it["due"],
                       "group": "도착" if n == 13 else "BL", "state": "done" if done else (it["urg"] or "future")})
    merged = {}
    for m in sorted(tl, key=lambda m: m["key"]):
        x = merged.get(m["key"])
        if x:
            if m["label"] not in x["label"].split("·"):
                x["label"] += "·" + m["label"]
            if RANK.get(m["state"], 1) > RANK.get(x["state"], 1):
                x["state"] = m["state"]
        else:
            merged[m["key"]] = dict(m)

    def sv(key):
        if key not in sched:
            return {"v": "", "dd": "", "state": ""}
        d, tm = sched[key]
        return {"v": fmt(d, tm), "dd": dday(d, today), "state": day_state(d, today)}

    def task(n):
        it = by_n.get(n)
        if not it or it["state"] in ("na", "opt"):
            return None
        return {"k": f"{n} {it['short']}", "v": it["done"] if it["state"] == "done" else it["due"],
                "state": it["state"], "urg": it["urg"], "auto": it["auto"] and it["state"] != "done", "task": True}

    move = [{"k": "포장", "v": fmt(pack_d) if pack_d else f.get("포장날짜", ""),
             "dd": dday(pack_d, today) if pack_d else "", "state": day_state(pack_d, today) if pack_d else ""},
            {"k": "출고", **sv("이사")}, {"k": "상차", **sv("상차")}, {"k": "도착지 배송", **sv("배송")}]
    ship = [{"k": "배·항차", "v": f.get("배 이름·항차", "")}, {"k": "구간", "v": f.get("선적항 → 도착항", "")},
            {"k": "서류마감", **sv("서류마감")}, {"k": "반입마감", **sv("반입마감")}, {"k": "ETD", **sv("ETD")}, {"k": "ETA", **sv("ETA")}]
    bl = [{"k": "BL 종류", "v": f.get("BL 종류", "")}, {"k": "HBL / MBL", "v": f.get("HBL / MBL", "")}]
    bl += [t for t in (task(n) for n in (8, 9, 11, 12)) if t]
    title = raw["title"]
    return {"title": title, "file": raw.get("file", ""), "fields": f, "items": items,
            "contract": contract.get("title", ""), "contractName": contract.get("name", ""),
            "dest": title.split("—", 1)[1].strip() if "—" in title else "",
            "done": sum(1 for i in live if i["state"] == "done"), "total": len(live),
            "next": f"{nxt['n']} {nxt['short']}" if nxt else "모두 완료",
            "nextDue": nxt["due"] if nxt else "", "nextUrg": nxt["urg"] if nxt else "",
            "nearest": f"{open_due[0]['short']} {open_due[0]['due']}" if open_due else "",
            "nearestKey": open_due[0]["dueKey"] if open_due else "9999",
            "over": sum(1 for i in items if i["urg"] == "over"),
            "sched": [f"{k} {fmt(*sched[k])}" for k in ("이사", "서류마감", "ETD", "ETA") if k in sched],
            "timeline": list(merged.values()), "move": move, "ship": ship, "bl": bl,
            "checked": raw.get("checked", ""), "notes": raw.get("notes", []), "requests": raw.get("requests", []),
            "autoNotes": auto_notes(f, items, flow, contract.get("name", "")), "jobs": []}


def parse_case_file(path):
    text = open(path, encoding="utf-8").read()
    m = re.search(r"^# 건:\s*(.*)$", text, re.M)
    title = m.group(1).strip() if m else os.path.basename(path)[:-3]
    fields = {}
    for key in FIELD_KEYS:
        fm = re.search(rf"^- {re.escape(key)}:\s*(.*)$", text, re.M)
        v = fm.group(1).strip() if fm else ""
        if v and v != TEMPLATE_VALUES.get(key) and not (v.startswith("(") and v.endswith(")")):
            fields[key.split("(")[0].strip()] = v
    sched = {}
    for line in section(text, "일정").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 2 and cells[1] and not set(cells[1]) <= {"-"} and cells[0] != "항목":
            sched[cells[0]] = cells[1]
    checked = ""
    hm = re.search(r"^## 일정\s*\((.*)\)\s*$", text, re.M)
    if hm:
        when = re.search(r"마지막 확인:\s*([^,]*)", hm.group(1))
        src = re.search(r"출처:\s*(.*)", hm.group(1))
        when = when.group(1).strip() if when else ""
        src = src.group(1).strip() if src else ""
        if "YYYY" not in when and when:
            checked = when + (f" · {src}" if src and src != "e-KMTC / 메일 제목" else "")
    items = {}
    for line in section(text, "업무").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 5 and cells[0].isdigit():
            items[int(cells[0])] = {"status": cells[2], "due": cells[3], "done": cells[4],
                                    "memo": cells[5] if len(cells) > 5 else ""}
    return {"title": title, "file": os.path.basename(path), "fields": fields, "sched": sched, "items": items,
            "checked": checked, "notes": [b for b in bullets(section(text, "특이사항")) if b],
            "requests": [b for b in bullets(section(text, "요청사항")) if b]}


def load_cases(flow, today):
    d = os.path.join(WORK, "건")
    if not os.path.isdir(d):
        return []
    out = []
    for name in sorted(os.listdir(d)):
        if name.endswith(".md") and not name.startswith("_"):
            try:
                out.append(compute_case(parse_case_file(os.path.join(d, name)), flow, today))
            except Exception as e:
                out.append({"title": f"{name} (읽기 실패: {e})", "fields": {}, "items": [], "done": 0,
                            "total": 0, "next": "", "nearest": "", "nearestKey": "9999", "over": 0, "sched": [],
                            "timeline": [], "move": [], "ship": [], "bl": [], "notes": [], "requests": [],
                            "autoNotes": [], "jobs": [], "checked": "", "dest": "", "file": name})
    return out


def link_jobs(cases, jobs, people):
    """작업판의 '건:' 칸(없으면 화주 이름·도착 나라·도착지 글)으로 건과 작업을 잇고, 지금 그 일을 하는 직원 이름을 붙인다."""
    for c in cases:
        c["jobs"] = []
        f = c.get("fields", {})
        keys = [k.upper() for k in (f.get("이름", ""), f.get("도착 나라", ""), c.get("dest", "")) if len(k) >= 2]
        for j in jobs:
            if j.get("stage") in ("완료", "반려"):
                continue
            link = (j.get("case") or "").strip().upper().replace(".MD", "")
            title = (j.get("title") or "").upper()
            if link:
                hit = link == c.get("file", "").upper().replace(".MD", "") or link in c["title"].upper()
            else:
                hit = any(k in title for k in keys)
            if hit:
                who = [p["name"] for p in people if p.get("task", "").startswith(j["id"] + " ")]
                c["jobs"].append({"id": j["id"], "title": j["title"], "stage": j["stage"], "who": who})


def sample_cases(flow, today):
    def s(k, tm=""):
        d = today + dt.timedelta(days=k)
        return f"{d.month}/{d.day}" + (f" {tm}" if tm else "")
    done = lambda k: {"status": "완료", "done": s(k)}
    checked = f"{(today - dt.timedelta(days=1)).isoformat()} 17:20 · e-KMTC"
    raws = [
        {"title": "HONG GILDONG — MEXICO CITY",
         "fields": {"이름": "HONG GILDONG", "포장날짜": s(-5), "계약": "유니콘SA 계약(주체) DOOR/FULL UNPACKING", "도착 나라": "멕시코", "운송": "FCL 20FT", "부킹 방식": "선사 직접",
                    "선사": "HMM", "파트너사": "PANTRANS", "부킹번호": "예시-0001", "배 이름·항차": "예시호 012E",
                    "선적항 → 도착항": "부산 → 만사니요(MEXICO CITY)", "BL 종류": "SEA WAYBILL", "HBL / MBL": "예시 HBL-01 / HDMU예시0001"},
         "sched": {"이사(출고)일": s(-5), "상차": s(-5), "서류마감(DOC CLS)": s(-4, "10:00"), "반입마감(CGO CLS)": s(-3, "17:00"),
                   "ETD": s(-1), "ETA": s(29), "도착지 배송(희망)": s(40)},
         "checked": checked,
         "notes": ["금고 1개 — 대체 품명은 파트너 회신 대기(PL에는 'STORAGE BOX'로 임시 표기)", "도착지 집주소 확정됨(화주 메일)"],
         "requests": ["도착 후 2주 뒤 배송 희망(집 수리 중)", "피아노 별도 포장, 보험 금액 따로 안내"],
         "items": {1: done(-12), 2: {"status": "해당없음"}, 3: done(-10), 4: done(-5), 5: done(-4), 6: done(-4),
                   7: done(-4), 8: done(-3), 9: done(-2), 10: {"status": "진행", "memo": "인보이스 출력, 지결 정리 중"},
                   14: {"status": "해당없음"}, 15: {"status": "진행", "memo": "PL 업로드 승인 대기"}}},
        {"title": "KIM CHEOLSU — GDANSK",
         "fields": {"이름": "KIM CHEOLSU", "포장날짜": s(3), "계약": "유니콘SA 계약(주체) DOOR/FULL UNPACKING", "도착 나라": "폴란드", "운송": "FCL 20FT", "부킹 방식": "포워더(예일)",
                    "선사": "머스크", "파트너사": "(유럽 파트너)", "배 이름·항차": "예시호 2551W", "선적항 → 도착항": "부산 → 그단스크",
                    "BL 종류": "서렌더"},
         "sched": {"이사(출고)일": s(3), "상차": s(3), "서류마감(DOC CLS)": s(4, "10:00"), "반입마감(CGO CLS)": s(5, "12:00"),
                   "ETD": s(10), "ETA": s(55)},
         "checked": checked,
         "notes": ["엘리베이터 없는 4층 — 현장 인원 1명 추가(작업지시서)"],
         "requests": ["와인 12병 넣어도 되는지 문의(화주) — 파트너 확인 필요", "출고 전날 오후에 통화 요청"],
         "items": {1: done(-3), 2: {"status": "해당없음"}, 3: {"status": "진행", "memo": "부킹 확정 대기, 오더장 초안 있음"},
                   7: {"status": "진행", "memo": "보험 품목 검토 중"}}},
        {"title": "LEE YOUNGHEE — CHENNAI",
         "fields": {"이름": "LEE YOUNGHEE", "포장날짜": s(-8), "계약": "파트너 노미 DOOR TO PORT SVC", "도착 나라": "인도", "운송": "FCL 20FT", "부킹 방식": "포워더",
                    "선사": "KMTC", "파트너사": "JOY LOGISTICS", "배 이름·항차": "예시호 0912S", "선적항 → 도착항": "부산 → 첸나이",
                    "BL 종류": "원본(OBL)"},
         "sched": {"이사(출고)일": s(-8), "상차": s(-8), "서류마감(DOC CLS)": s(-7, "10:00"), "반입마감(CGO CLS)": s(-6, "17:00"),
                   "ETD": s(-3), "ETA": s(22)},
         "checked": f"{(today - dt.timedelta(days=4)).isoformat()} 09:10 · 포워더 메일",
         "notes": ["GST 등록증 최신 주소 받음 — Notify 주소 바뀜"],
         "requests": ["도착지에서 가구 조립 서비스 요청(화주)", "배송 전날 연락"],
         "items": {1: done(-15), 2: {"status": "해당없음"}, 3: done(-14), 4: done(-8), 5: done(-7), 6: done(-7),
                   7: done(-7), 8: done(-6), 9: {"status": "진행", "memo": "파트너 회신 없음 → 리마인드 초안"},
                   10: done(-2), 11: {"status": "진행"}, 14: {"status": "해당없음"}}},
    ]
    return [compute_case(r, flow, today) for r in raws]


# ---------- 활동 기록 ----------
def load_events(limit=200):
    if not os.path.isfile(LOG):
        return []
    with open(LOG, encoding="utf-8") as f:
        lines = f.readlines()[-limit:]
    out = []
    for l in lines:
        try:
            out.append(json.loads(l))
        except Exception:
            pass
    return out


def record_hook_event():
    raw = sys.stdin.read() if not sys.stdin.isatty() else ""
    try:
        ev = json.loads(raw) if raw.strip() else {}
    except Exception:
        ev = {}
    name = ev.get("hook_event_name", "")
    tool = ev.get("tool_name", "")
    tin = ev.get("tool_input") or {}
    agent_type = ev.get("agent_type") or ""
    item = None
    if name == "PreToolUse" and tool in ("Agent", "Task"):
        role = role_of(tin.get("subagent_type", "")) or role_of(tin.get("prompt", "")[:300])
        item = {"who": role or "worker", "what": "start", "text": tin.get("description", "")}
    elif name == "SubagentStart":
        item = {"who": role_of(agent_type) or "worker", "what": "start", "text": ""}
    elif name == "SubagentStop":
        item = {"who": role_of(agent_type) or "worker", "what": "stop", "text": ""}
    # PostToolUse·Stop은 기록 없이 현황판만 다시 만든다(활동 목록이 지저분해지지 않게)
    if item:
        item["t"] = now().isoformat(timespec="seconds")
        item["id"] = ev.get("agent_id", "")
        os.makedirs(WORK, exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")


# ---------- 직원 상태 ----------
def staff_state(jobs, events):
    """직원별 지금 상태. 작업판의 '진행중' 줄과 최근 30분 시작·끝 기록을 함께 본다."""
    staff = {r: [] for r in ROLES}
    for j in jobs:
        if j["stage"] in ("승인대기", "완료", "반려"):
            continue
        for r in j["rows"]:
            role = role_of(r["담당"])
            if role and "진행" in r["상태"]:
                slot = person_slot(role, r["담당"])
                staff[role].append((slot, f"{j['id']} {r['범위']}"))
    cutoff = now() - dt.timedelta(minutes=30)
    live = {}
    for e in events:
        try:
            t = dt.datetime.fromisoformat(e["t"])
        except Exception:
            continue
        if t < cutoff or e.get("who") not in staff:
            continue
        key = (e["who"], e.get("id") or e.get("text") or "")
        if e["what"] == "start":
            live[key] = e.get("text") or "일하는 중"
        elif e["what"] == "stop":
            for k in [k for k in live if k[0] == e["who"]][:1]:
                live.pop(k, None)
    for (who, _), text in live.items():
        job = text.split(" ")[0]
        if not any(s.split(" ")[0] == job for _, s in staff[who]):
            staff[who].append((None, text))
    staff = {role: seat(role, items) for role, items in staff.items()}
    open_jobs = [j for j in jobs if j["stage"] not in ("완료", "반려")]
    if open_jobs and not staff["lead"] and not any(any(staff[k]) for k in ("reader", "worker", "reviewer", "operator")):
        staff["lead"] = [f"{open_jobs[0]['id']} 챙기는 중"]
    return staff


def person_slot(role, text):
    """담당 칸에 한 사람 이름만 있으면 그 사람 자리 번호(예: 도훈 → 1). 없거나 여럿이면 None."""
    hits = [i for i, p in enumerate(PEOPLE.get(role, [])) if p.get("이름") and p["이름"] in (text or "")]
    return hits[0] if len(hits) == 1 else None


def seat(role, items):
    """(자리, 일) 목록을 직원 자리 순서의 목록으로. 이름이 적힌 일은 그 사람 자리, 나머지는 빈자리부터. 빈자리는 ''."""
    n = max(len(PEOPLE.get(role, [])), 1)
    seats, rest = [""] * n, []
    for slot, text in items:
        if slot is not None and slot < n and not seats[slot]:
            seats[slot] = text
        else:
            rest.append(text)
    for text in list(rest):
        if "" in seats:
            seats[seats.index("")] = text
            rest.remove(text)
    out = seats + rest
    while out and out[-1] == "":
        out.pop()
    return out


def look_of(p):
    """직원.json의 '모습'(머리색·머리·옷·옷색·소품)을 그림용으로. 없으면 None(기본 모습)."""
    m = p.get("모습")
    if not isinstance(m, dict) or not m:
        return None
    acc = m.get("소품") or []
    if isinstance(acc, str):
        acc = [a.strip() for a in acc.split(",") if a.strip()]
    return {"hair": m.get("머리색", ""), "style": m.get("머리", ""), "top": m.get("옷", ""),
            "topColor": m.get("옷색", ""), "acc": list(acc)}


def people_view(staff):
    """현황판 위 직원 줄·사무실 그림에 쓰는 직원별 이름·직함·색·지금 하는 일."""
    out = []
    for role in ROLES:
        people = PEOPLE.get(role, [])
        tasks = staff.get(role, [])
        extra = max(len(tasks) - len(people), 0)
        for i, p in enumerate(people):
            task = tasks[i] if i < len(tasks) else ""
            if task and extra and i == len(people) - 1:
                task = f"{task} 외 {extra}건"
            out.append({"role": role, "slot": i, "name": p.get("이름", role), "title": p.get("직함", ""),
                        "job": p.get("역할", ""), "color": p.get("색", "#888"), "task": task, "look": look_of(p)})
    return out


# ---------- 일 주고받기(사무실 그림이 걸어가는 장면으로 보여 줌) ----------
JOB_RE = re.compile(r"\d{4}-\d+")
KIND_WORD = {"dispatch": "맡김", "pass": "넘김", "report": "보고", "approve": "승인 요청", "mail": "메일 접수"}


def person_name(role, slot=0):
    if role == "tray":
        return "승인함"
    if role == "inbox":
        return "메일함"
    ps = PEOPLE.get(role, [])
    if not ps:
        return role
    return ps[min(slot or 0, len(ps) - 1)].get("이름", role)


def handoffs(jobs, events, limit=8):
    """누가 누구에게 일을 넘겼는지. 활동 기록(직원 시작·끝)을 먼저 보고, 기록에 없는 것은 작업판 상태로 채운다."""
    out = []

    def add(ts, fr, fs, to, ts_slot, kind, job, text):
        out.append({"ts": ts, "t": ts[11:16], "from": fr, "fromSlot": fs or 0, "to": to, "toSlot": ts_slot or 0,
                    "kind": kind, "word": KIND_WORD[kind], "job": job, "text": text,
                    "fromName": person_name(fr, fs), "toName": person_name(to, ts_slot)})

    cutoff = now() - dt.timedelta(hours=12)
    opened = {r: [] for r in ROLES}
    last_done = {}
    for e in events:
        who, what, text, ts = e.get("who"), e.get("what"), e.get("text") or "", e.get("t", "")
        try:
            if dt.datetime.fromisoformat(ts) < cutoff:
                continue
        except Exception:
            continue
        if who not in ROLES:
            continue
        m = JOB_RE.search(text)
        job = m.group(0) if m else ""
        if what == "start" and who != "lead":
            slot = person_slot(who, text)
            if slot is None:
                used = {s for _, _, s in opened[who]}
                slot = next((i for i in range(max(len(PEOPLE.get(who, [])), 1)) if i not in used), 0)
            prev = last_done.pop(job, None) if job else None
            if prev and prev[0] != who:
                add(ts, prev[0], prev[1], who, slot, "pass", job, text)
            else:
                add(ts, "lead", 0, who, slot, "dispatch", job, text)
            opened[who].append((text, job, slot))
        elif what == "stop" and opened.get(who):
            text0, job0, slot0 = opened[who].pop(0)
            if job0:
                last_done[job0] = (who, slot0, ts, text0)
        elif what == "act" and who == "lead":
            prev = last_done.pop(job, None) if job else None
            if prev:
                add(ts, prev[0], prev[1], "lead", 0, "report", job, prev[3])
            if "승인" in text:
                add(ts, "lead", 0, "tray", 0, "approve", job, text)
            elif "접수" in text:
                add(ts, "inbox", 0, "lead", 0, "mail", job, text)
    for job, (fr, fs, ts, text) in last_done.items():  # 끝낸 뒤 다음 사람이 없으면 팀장에게 보고
        add(ts, fr, fs, "lead", 0, "report", job, text)

    covered = {(h["job"], h["to"]) for h in out} | {(h["job"], h["kind"]) for h in out}
    year = now().year
    for j in jobs:
        jid, mt = j["id"], j.get("mtime") or ""
        ts = f"{year}-{mt[:2]}-{mt[3:5]}T{mt[6:11]}:00+09:00" if re.match(r"\d\d-\d\d \d\d:\d\d", mt) else now().isoformat(timespec="seconds")
        if j["stage"] == "승인대기" and (jid, "approve") not in covered:
            add(ts, "lead", 0, "tray", 0, "approve", jid, f"{jid} {j['title']}")
        elif j["stage"] == "접수" and (jid, "mail") not in covered:
            add(ts, "inbox", 0, "lead", 0, "mail", jid, f"{jid} {j['title']}")
        elif j["stage"] not in ("완료", "반려", "승인대기"):
            prev, count = None, {}
            for r in j["rows"]:
                role = role_of(r["담당"])
                if not role or role == "lead":
                    continue
                slot = person_slot(role, r["담당"])
                if slot is None:
                    slot = count.get(role, 0)
                if "완료" in r["상태"]:
                    prev = (role, slot)
                elif "진행" in r["상태"]:
                    count[role] = count.get(role, 0) + 1
                    if (jid, role) not in covered:
                        if prev and prev[0] != role:
                            add(ts, prev[0], prev[1], role, slot, "pass", jid, f"{jid} {r['범위']}")
                        else:
                            add(ts, "lead", 0, role, slot, "dispatch", jid, f"{jid} {r['범위']}")
    out.sort(key=lambda h: h["ts"])
    return out[-limit:]


# ---------- 예시 자료 ----------
def sample():
    t = now()
    jobs = [
        {"id": f"{t:%m%d}-1", "title": "수기 PL 입력 (135박스, 멕시코행)", "status": "승인대기", "stage": "승인대기",
         "rows": [{"담당": "worker", "범위": "1~70번", "상태": "완료"}, {"담당": "worker", "범위": "71~135번", "상태": "완료"},
                  {"담당": "reviewer", "범위": "전체", "상태": "완료"}],
         "changed": 23, "checks": ["LOTION·SHAMPOO 대신 쓸 품명(멕시코 금지품목)", "실제 도착지: 윈사비스 배 시트 확인",
                                   "88번 박스 손글씨 판독 어려움 — 원본 사진 확인"],
         "review": "2차 검토 통과", "answer": "", "mtime": f"{t:%m-%d %H:%M}"},
        {"id": f"{t:%m%d}-2", "title": "이삿짐 보험 신청서 품목 검토", "status": "진행중", "stage": "검토",
         "rows": [{"담당": "worker", "범위": "품목 판정표", "상태": "완료"}, {"담당": "reviewer", "범위": "판정 근거 대조", "상태": "진행중"}],
         "changed": 0, "checks": [], "review": "검토 중", "answer": "", "mtime": f"{t:%m-%d %H:%M}"},
        {"id": f"{t:%m%d}-3", "title": "GDANSK 부킹 메일 초안", "status": "진행중", "stage": "실무",
         "rows": [{"담당": "worker", "범위": "메일 초안", "상태": "진행중"}],
         "changed": 0, "checks": [], "review": "검토 전", "answer": "", "mtime": f"{t:%m-%d %H:%M}"},
        {"id": f"{t:%m%d}-4", "title": "벨기에 해외이사 가이드 3장", "status": "진행중", "stage": "자료정리",
         "rows": [{"담당": "reader", "범위": "메일 5통 통관서류 발췌", "상태": "진행중"}],
         "changed": 0, "checks": [], "review": "검토 전", "answer": "", "mtime": f"{t:%m-%d %H:%M}"},
        {"id": f"{(t - dt.timedelta(days=1)):%m%d}-2", "title": "출발지 이사일 서류 관리 엑셀 갱신", "status": "완료", "stage": "완료",
         "rows": [], "changed": 4, "checks": [], "review": "1차 검토 통과", "answer": "승인", "mtime": ""},
    ]
    events = []
    story = [(55, "worker", "start", "1212-2 보험 품목 판정표"), (47, "worker", "stop", ""),
             (42, "lead", "act", "1212-1 접수"), (40, "worker", "start", "1212-1 PL 1~70번"),
             (40, "worker", "start", "1212-1 PL 71~135번"), (22, "worker", "stop", ""), (21, "worker", "stop", ""),
             (19, "reviewer", "start", "1212-1 PL 검토"), (11, "reviewer", "stop", ""),
             (10, "lead", "act", "1212-1 승인 요청"), (8, "reader", "start", "1212-4 통관서류 발췌"),
             (5, "worker", "start", "1212-3 부킹 메일 초안"), (3, "reviewer", "start", "1212-2 판정 근거 대조"),
             (1, "operator", "start", "1212-1 윈사비스 HBL 화물정보")]
    for mins, who, what, text in story:
        events.append({"t": (t - dt.timedelta(minutes=mins)).isoformat(timespec="seconds"),
                       "who": who, "what": what, "text": text.replace("1212", f"{t:%m%d}")})
    return jobs, events


# ---------- 만들기 ----------
def build(example=False):
    mod, flow = load_flow()
    today = now().date()
    if example:
        jobs, events = sample()
        cases = sample_cases(flow, today)
        out = os.path.join(WORK, "현황판_예시.html")
    else:
        jobs, events, cases = load_jobs(), load_events(), load_cases(flow, today)
        out = os.path.join(WORK, "현황판.html")
    staff = staff_state(jobs, events)
    people = people_view(staff)
    link_jobs(cases, jobs, people)
    data = {
        "updated": now().strftime("%Y-%m-%d %H:%M:%S"),
        "example": example,
        "jobs": jobs,
        "staff": staff,
        "people": people,
        "handoffs": handoffs(jobs, events),
        "events": [{"t": e["t"][11:16], "who": display_name(e.get("who")),
                    "what": "" if e.get("what") == "stop" and not e.get("text") else
                    {"start": "시작", "stop": "끝", "act": ""}.get(e.get("what"), ""),
                    "text": e.get("text") or ("맡은 일 끝냄" if e.get("what") == "stop" else "")}
                   for e in reversed(events[-20:])],
        "stages": STAGES,
        "cases": cases,
        "today": fmt(today),
        "todayKey": today.isoformat(),
        "flow": [{"n": s["n"], "short": s["short"], "name": s["name"], "phase": s["phase"],
                  "gate": s["approve"] not in ("", "-"), "rule": s["rule"]} for s in flow["steps"]],
        "phases": flow.get("phases", []),
        "dueList": sorted([{"case": c["title"], "n": i["n"], "short": i["short"], "due": i["due"], "urg": i["urg"],
                            "key": i["dueKey"], "auto": i["auto"], "status": i["status"]}
                           for c in cases for i in c["items"] if i["urg"] in ("over", "today", "tomorrow")],
                          key=lambda x: x["key"]),
    }
    html = open(TEMPLATE, encoding="utf-8").read()
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    html = html.replace("/*DATA*/null", payload, 1)
    try:  # 업무 흐름 지도를 현황판 안에도 넣어 둔다(현황판 파일만 따로 열어도 지도가 보이게)
        map_html = mod.render()[0] if mod else ""
    except Exception as e:
        map_html = ""
        sys.stderr.write(f"지도 넣기 실패: {e}\n")
    html = html.replace("/*MAP*/null", json.dumps(map_html, ensure_ascii=False).replace("</", "<\\/") if map_html else "null", 1)
    os.makedirs(WORK, exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        f.write(html)
    try:  # 프로세스 지도도 같이 갱신(업무카드가 바뀌었을 수 있음)
        if mod:
            mod.build()
    except Exception as e:
        sys.stderr.write(f"프로세스 지도 갱신 실패: {e}\n")
    return out


def main():
    args = sys.argv[1:]
    try:
        if "--hook" in args:
            record_hook_event()
        path = build(example="--예시" in args)
        if "--hook" not in args:
            print(path)
    except Exception as e:  # 훅에서 실패해도 Claude 작업을 막지 않는다
        if "--hook" not in args:
            raise
        sys.stderr.write(f"현황판 갱신 실패: {e}\n")
    sys.exit(0)


if __name__ == "__main__":
    main()
