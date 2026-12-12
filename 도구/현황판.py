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

ROLE_NAMES = {"reader": "자료정리", "worker": "실무", "reviewer": "검토", "lead": "팀장"}
STAGES = ["접수", "자료정리", "실무", "검토", "승인대기", "완료"]


def now():
    return dt.datetime.now(KST)


def role_of(text):
    t = (text or "").lower()
    for key in ("reviewer", "reader", "worker"):
        if key in t:
            return key
    if "검토" in t:
        return "reviewer"
    if "자료" in t:
        return "reader"
    if "실무" in t:
        return "worker"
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
        "id": job_id, "title": title, "status": status, "stage": stage, "rows": rows,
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


# ---------- 아웃바운드 건 ----------
CASE_KEYS = {"서류마감": "서류마감", "반입마감": "반입마감", "ETD": "ETD", "이사": "이사일"}


def parse_case(path):
    text = open(path, encoding="utf-8").read()
    m = re.search(r"^# 건:\s*(.*)$", text, re.M)
    title = m.group(1).strip() if m else os.path.basename(path)[:-3]
    steps = re.findall(r"^- \[( |x|X)\] (\d+) (.+)$", text, re.M)
    done = sum(1 for c, _, _ in steps if c.lower() == "x")
    nxt = next((f"{n} {label.split('(')[0].strip()}" for c, n, label in steps if c == " "), "모두 완료")
    sched = []
    for line in section(text, "일정").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 2 and cells[1] and not set(cells[1]) <= {"-"}:
            for key, label in CASE_KEYS.items():
                if cells[0].startswith(key):
                    sched.append(f"{label} {cells[1]}")
    return {"title": title, "done": done, "total": len(steps) or 13, "next": nxt, "sched": sched}


def load_cases():
    d = os.path.join(WORK, "건")
    if not os.path.isdir(d):
        return []
    out = []
    for name in sorted(os.listdir(d)):
        if name.endswith(".md") and not name.startswith("_"):
            try:
                out.append(parse_case(os.path.join(d, name)))
            except Exception as e:
                out.append({"title": f"{name} (읽기 실패: {e})", "done": 0, "total": 13, "next": "", "sched": []})
    return out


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
    staff = {"lead": [], "reader": [], "worker": [], "reviewer": []}
    for j in jobs:
        if j["stage"] in ("승인대기", "완료", "반려"):
            continue
        for r in j["rows"]:
            role = role_of(r["담당"])
            if role and "진행" in r["상태"]:
                staff[role].append(f"{j['id']} {r['범위']}")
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
        if not any(s.split(" ")[0] == job for s in staff[who]):
            staff[who].append(text)
    open_jobs = [j for j in jobs if j["stage"] not in ("완료", "반려")]
    if open_jobs and not any(staff[k] for k in ("reader", "worker", "reviewer")):
        staff["lead"].append(f"{open_jobs[0]['id']} 챙기는 중")
    return staff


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
    for mins, who, what, text in [(42, "lead", "act", "1212-1 접수"), (40, "worker", "start", "1212-1 PL 1~70번"),
                                  (40, "worker", "start", "1212-1 PL 71~135번"), (21, "worker", "stop", ""),
                                  (19, "reviewer", "start", "1212-1 PL 검토"), (11, "reviewer", "stop", ""),
                                  (10, "lead", "act", "1212-1 승인 요청"), (6, "reader", "start", "1212-4 통관서류 발췌"),
                                  (4, "worker", "start", "1212-3 부킹 메일"), (2, "reviewer", "start", "1212-2 판정 근거 대조")]:
        events.append({"t": (t - dt.timedelta(minutes=mins)).isoformat(timespec="seconds"),
                       "who": who, "what": what, "text": text.replace("1212", f"{t:%m%d}")})
    cases = [
        {"title": "HONG GILDONG — MEXICO CITY", "done": 9, "total": 13, "next": "10 선사 비용 지불",
         "sched": ["서류마감 12/16 10:00", "ETD 12/20"]},
        {"title": "KIM CHEOLSU — GDANSK", "done": 2, "total": 13, "next": "3 윈사비스 부킹정보 입력",
         "sched": ["이사일 12/22", "서류마감 12/23 10:00"]},
    ]
    return jobs, events, cases


# ---------- 만들기 ----------
def build(example=False):
    if example:
        jobs, events, cases = sample()
        out = os.path.join(WORK, "현황판_예시.html")
    else:
        jobs, events, cases = load_jobs(), load_events(), load_cases()
        out = os.path.join(WORK, "현황판.html")
    data = {
        "updated": now().strftime("%Y-%m-%d %H:%M:%S"),
        "example": example,
        "jobs": jobs,
        "staff": staff_state(jobs, events),
        "events": [{"t": e["t"][11:16], "who": ROLE_NAMES.get(e.get("who"), e.get("who")),
                    "what": "" if e.get("what") == "stop" and not e.get("text") else
                    {"start": "시작", "stop": "끝", "act": ""}.get(e.get("what"), ""),
                    "text": e.get("text") or ("맡은 일 끝냄" if e.get("what") == "stop" else "")}
                   for e in reversed(events[-20:])],
        "stages": STAGES,
        "cases": cases,
    }
    html = open(TEMPLATE, encoding="utf-8").read()
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    html = html.replace("/*DATA*/null", payload, 1)
    os.makedirs(WORK, exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        f.write(html)
    try:  # 프로세스 지도도 같이 갱신(업무카드가 바뀌었을 수 있음)
        import importlib.util
        spec = importlib.util.spec_from_file_location("지도", os.path.join(ROOT, "도구", "프로세스지도.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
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
