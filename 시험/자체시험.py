"""자체 시험: AI 없이 도구들이 제대로 도는지 한 번에 확인한다. 아웃룩은 가짜(시험/가짜아웃룩)로 대신한다.
진짜 작업물 폴더는 건드리지 않고 임시 폴더에서 돈다.

사용: python 시험/자체시험.py
"""
import datetime as dt
import json
import os
import re
import runpy
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAKE = os.path.join(ROOT, "시험", "가짜아웃룩")
TMP = tempfile.mkdtemp(prefix="ai_office_test_")
ENV = dict(os.environ, AI_OFFICE_WORK=TMP, PYTHONIOENCODING="utf-8",
           PYTHONPATH=FAKE + os.pathsep + os.environ.get("PYTHONPATH", ""))
RESULTS = []

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


def check(name, cond, note=""):
    RESULTS.append(bool(cond))
    print(f"[{'통과' if cond else '실패'}] {name}" + (f" — {note}" if note and not cond else ""))


def run(args, stdin=None):
    return subprocess.run([sys.executable] + args, cwd=ROOT, env=ENV, input=stdin,
                          capture_output=True, text=True, encoding="utf-8")


def board_data(path):
    html = open(path, encoding="utf-8").read()
    m = re.search(r"const DATA = (\{.*?\});\n", html, re.S)
    return json.loads(m.group(1)) if m else None


def test_view_compare():
    import openpyxl
    from openpyxl.styles import PatternFill
    a, b = os.path.join(TMP, "a.xlsx"), os.path.join(TMP, "b.xlsx")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws["A1"] = "NO.1"
    ws["C5"].fill = PatternFill("solid", fgColor="FFFF0000")
    wb.save(a)
    ws["B1"] = "KITCHEN STUFF"
    ws["C5"] = 2650
    ws["C5"].fill = PatternFill(fill_type=None)
    wb.save(b)
    out = run(["도구/보기.py", a]).stdout
    check("보기.py: 값과 빨간 칸을 글자로 보여 줌", "NO.1" in out and "빨강" in out, out[:200])
    out = run(["도구/비교.py", a, b]).stdout
    check("비교.py: 바뀐 칸 2개를 찾음", "달라진 곳 2개" in out, out[:200])


def test_board_and_case():
    r = run(["도구/현황판.py", "--예시"])
    d = board_data(os.path.join(TMP, "현황판_예시.html"))
    check("현황판 예시 화면 생성", r.returncode == 0 and d and d["jobs"], r.stderr[-300:])
    hos = (d or {}).get("handoffs", [])
    kinds = {h["kind"] for h in hos}
    sj = json.load(open(os.path.join(ROOT, "직원.json"), encoding="utf-8"))
    w2, rv, w1 = sj["worker"][1]["이름"], sj["reviewer"][0]["이름"], sj["worker"][0]["이름"]
    check(f"현황판: 일 주고받기 계산(맡김·넘김·보고·승인 요청, {w2} → {rv} 넘김)",
          {"dispatch", "pass", "report", "approve"} <= kinds and any(h["kind"] == "pass" and h["fromName"] == w2 and h["toName"] == rv for h in hos)
          and [h["ts"] for h in hos] == sorted(h["ts"] for h in hos), str([(h["kind"], h["fromName"], h["toName"]) for h in hos]))
    kim = next((c for c in (d or {}).get("cases", []) if c["title"].startswith("KIM")), {})
    check(f"현황판: 건 카드에 관련 작업과 지금 하는 직원 이름이 붙음(GDANSK 메일 → {w1})",
          any(j["who"] == [w1] for j in kim.get("jobs", [])), str(kim.get("jobs")))
    os.makedirs(os.path.join(TMP, "건"), exist_ok=True)
    case = open(os.path.join(ROOT, "양식", "건_체크리스트.md"), encoding="utf-8").read()
    case = (case.replace("# 건: (화주 영문 이름) — (도착지)", "# 건: TEST SHIPPER — SINGAPORE")
                .replace("- 포장날짜:", "- 포장날짜: 12/10")
                .replace("- 배 이름·항차:", "- 배 이름·항차: SKY VICTORIA 2601S")
                .replace("| 1 | 작업지시서 | 예정 | | | |", "| 1 | 작업지시서 | 완료 | | 12/8 | |")
                .replace("| 2 | 보관 후 부킹 | 예정 | | | |", "| 2 | 보관 후 부킹 | 해당없음 | | | |")
                .replace("| 3 | 부킹 | 예정 | | | |", "| 3 | 부킹 | 완료 | | 12/9 | |")
                .replace("| 서류마감(DOC CLS) | |", "| 서류마감(DOC CLS) | 2099-01-16 10:00 |")
                .replace("| ETD | |", "| ETD | 2099-01-20 |")
                .replace("- 도착 나라: (예: 멕시코 — 적으면 업무카드의 나라별 특이사항이 현황판에 자동으로 붙음)", "- 도착 나라: 싱가포르")
                .replace("## 특이사항 (이 건만의 것)\n", "## 특이사항 (이 건만의 것)\n- 피아노 있음\n")
                .replace("## 요청사항 (화주·파트너가 부탁한 것)\n", "## 요청사항 (화주·파트너가 부탁한 것)\n- 배송 전날 연락\n"))
    assert "- 피아노 있음" in case and "- 배송 전날 연락" in case and "도착 나라: 싱가포르" in case
    open(os.path.join(TMP, "건", "TEST.md"), "w", encoding="utf-8").write(case)
    partner = case.replace("# 건: TEST SHIPPER — SINGAPORE", "# 건: TEST PARTNER — CHENNAI").replace(
        "- 계약: (작업지시서 보고 하나만: 유니콘SA 계약(주체) DOOR/FULL UNPACKING / 파트너 노미 DOOR TO PORT SVC)",
        "- 계약: 파트너 노미 DOOR TO PORT SVC")
    assert "- 계약: 파트너 노미 DOOR TO PORT SVC" in partner
    open(os.path.join(TMP, "건", "TEST2.md"), "w", encoding="utf-8").write(partner)
    r = run(["도구/현황판.py"])
    d = board_data(os.path.join(TMP, "현황판.html"))
    c = d["cases"][0] if d and d.get("cases") else {}
    items = {i["n"]: i for i in c.get("items", [])}
    check("현황판: 건 체크리스트 15개 업무 읽음(완료 2, 해당없음 1 → 2/14, 다음 4 PL)",
          len(items) == 15 and c.get("done") == 2 and c.get("total") == 14 and c.get("next", "").startswith("4"), str(c)[:300])
    check("현황판: 비어 있는 마감일자를 일정으로 자동 계산(PL=서류마감, 지결=ETD+1 10:00, 최종BL=ETD+2)",
          items.get(4, {}).get("auto") and "1/16" in items[4]["due"] and "1/21" in items.get(10, {}).get("due", "")
          and "10:00" in items[10]["due"] and "1/22" in items.get(12, {}).get("due", ""),
          str({k: (v["due"], v["auto"]) for k, v in items.items()})[:300])
    autos = c.get("autoNotes", [])
    check("현황판: 건의 특이사항·요청사항을 읽고, 양식 안내 문구(운송: FCL / LCL / … 항공)는 값으로 안 씀",
          c.get("notes") == ["피아노 있음"] and c.get("requests") == ["배송 전날 연락"] and "운송" not in c.get("fields", {})
          and not any(n["kind"] == "항공" for n in autos), str({k: c.get(k) for k in ("notes", "requests", "fields")})[:300])
    check("현황판: 나라별 특이사항 자동 연결(동남아 12번은 붙고, 끝난 3번 부킹 것은 안 붙음)",
          any(n["who"] == "동남아" and 12 in n["steps"] for n in autos) and not any(3 in n["steps"] for n in autos),
          str([(n["who"], n["steps"]) for n in autos]))
    p2 = d["cases"][1] if len(d.get("cases", [])) > 1 else {}
    it2 = {i["n"]: i for i in p2.get("items", [])}
    check("현황판: 파트너 노미 DOOR TO PORT 건은 그 체크리스트로(12번 DN·보험증권, 13번 선택이라 2/13)",
          c.get("contract", "").startswith("유니콘SA") and p2.get("contract", "").startswith("파트너 노미")
          and "DN" in it2.get(12, {}).get("name", "") and it2.get(13, {}).get("state") == "opt"
          and p2.get("total") == 13 and any(n["kind"] == "계약" and 12 in n["steps"] for n in p2.get("autoNotes", [])),
          str({k: p2.get(k) for k in ("contract", "total")}) + str({n: (it2.get(n, {}).get("short"), it2.get(n, {}).get("state")) for n in (12, 13)}))
    import importlib.util
    spec = importlib.util.spec_from_file_location("hb2", os.path.join(ROOT, "도구", "현황판.py"))
    hb2 = importlib.util.module_from_spec(spec); spec.loader.exec_module(hb2)
    _, flow = hb2.load_flow()
    today = dt.date(2099, 1, 10)
    raw = {"title": "T — X", "fields": {"부킹 방식": "포워더(예일)"}, "sched": {"ETD": "2099-01-20"}, "items": {}}
    fw = {i["n"]: i for i in hb2.compute_case(raw, flow, today)["items"]}
    raw["fields"]["부킹 방식"] = "선사 직접(KMTC)"
    ln = {i["n"]: i for i in hb2.compute_case(raw, flow, today)["items"]}
    check("현황판: 10번 지결 자동 마감은 선사 직접 건만(ETD+1), 포워더 건은 인보이스 받는 날이 달라 비움",
          fw[10]["due"] == "" and ln[10]["due"].startswith("1/21") and "10:00" in ln[10]["due"], f"{fw[10]['due']!r} {ln[10]['due']!r}")
    labels = " ".join(m["label"] for m in c.get("timeline", []))
    check("현황판: 일정 타임라인에 서류마감·ETD·최종BL이 날짜순으로", all(k in labels for k in ("서류마감", "ETD", "최종BL"))
          and [m["key"] for m in c["timeline"]] == sorted(m["key"] for m in c["timeline"]), labels)


def test_process_map():
    r = run(["도구/프로세스지도.py"])
    path = os.path.join(TMP, "프로세스지도.html")
    ok = r.returncode == 0 and os.path.isfile(path)
    d = None
    if ok:
        html = open(path, encoding="utf-8").read()
        m = re.search(r"const D = (\{.*?\}) \|\|", html, re.S)
        d = json.loads(m.group(1)) if m else None
    check("프로세스 지도: 15개 업무, 계약 종류 2개, 특이사항 표 5개를 읽어 그림",
          d and len(d["steps"]) == 15 and len(d["groups"]) == 5 and sum(len(s["ex"]) for s in d["steps"]) > 0
          and [c["name"] for c in d.get("contracts", [])] == ["유니콘SA 계약", "파트너 노미"],
          r.stdout + r.stderr[-300:])
    if d:
        gates = [s["n"] for s in d["steps"] if s["approve"] not in ("", "-")]
        check("프로세스 지도: 승인 업무는 밖으로 보내는 것만(3·5·6·7·8·9·10·11·12·14·15)", gates == [3, 5, 6, 7, 8, 9, 10, 11, 12, 14, 15], str(gates))


def test_mail_watch():
    r = run(["도구/메일감시.py"])
    jobs = [n for n in os.listdir(TMP) if re.match(r"^\d{4}-\d+$", n)]
    check("메일감시: 스케줄 변경 메일 1통만 골라 작업판 생성", "새 스케줄 변경 메일" in r.stdout and len(jobs) == 1,
          r.stdout + r.stderr[-300:])
    if jobs:
        board = open(os.path.join(TMP, jobs[0], "작업판.md"), encoding="utf-8").read()
        check("메일감시: 관련 건(TEST.md)을 글자로 찾아 적음", "작업물/건/TEST.md" in board, board[-300:])
        check("메일감시: 메일 본문·첨부 저장", os.path.isfile(os.path.join(TMP, jobs[0], "원본", "메일.txt"))
              and os.path.isfile(os.path.join(TMP, jobs[0], "원본", "notice.pdf")))
    r = run(["도구/메일감시.py"])
    check("메일감시: 같은 메일을 두 번 접수하지 않음", "없음" in r.stdout, r.stdout)
    d = board_data(os.path.join(TMP, "현황판.html"))
    check("현황판: 접수된 메일 작업이 보임", d and any(j["stage"] == "접수" for j in d["jobs"]))


def test_send_with_approval():
    os.environ["AI_OFFICE_WORK"] = TMP
    sys.path.insert(0, FAKE)
    m = runpy.run_path(os.path.join(ROOT, "도구", "메일감시.py"))
    draft = os.path.join(TMP, "초안.json")
    json.dump({"답장할_메일": "E3", "참조": "team@example.com", "본문": "안녕하세요?\n부킹 부탁드립니다.", "첨부": []},
              open(draft, "w", encoding="utf-8"), ensure_ascii=False)
    m["make_draft"](draft)
    try:
        m["send_draft"]("R-E3", "")
        check("발송: 승인 문구 없으면 거부", False)
    except SystemExit:
        check("발송: 승인 문구 없으면 거부", True)
    m["send_draft"]("R-E3", "TEST-1 14:00 대화 승인")
    log = os.path.join(TMP, "발송기록.jsonl")
    check("발송: 승인 뒤 보내고 기록 남김", os.path.isfile(log) and "TEST-1" in open(log, encoding="utf-8").read())
    try:
        m["send_draft"]("R-E3", "TEST-1 14:01 대화 승인")
        check("발송: 같은 메일 두 번 보내기 막음", False)
    except SystemExit:
        check("발송: 같은 메일 두 번 보내기 막음", True)


def test_hooks():
    hook = os.path.join(ROOT, ".claude", "hooks", "board_hook.py")
    run([hook], json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Agent",
                            "tool_input": {"subagent_type": "worker", "description": "TEST-2 PL 1~40번"}}))
    run([hook], json.dumps({"hook_event_name": "SubagentStop", "agent_type": "worker", "agent_id": "x"}))
    acts = open(os.path.join(TMP, "활동.jsonl"), encoding="utf-8").read()
    check("훅: 직원 시작·끝을 활동 기록에 남김", "TEST-2 PL 1~40번" in acts and '"stop"' in acts, acts[-300:])
    run([hook], json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Agent",
                            "tool_input": {"subagent_type": "operator", "description": "TEST-3 윈사비스 조회"}}))
    d = board_data(os.path.join(TMP, "현황판.html"))
    people = (d or {}).get("people", [])
    staff = json.load(open(os.path.join(ROOT, "직원.json"), encoding="utf-8"))
    names = [p["이름"] for k in ("lead", "reader", "worker", "reviewer", "operator") for p in staff[k]]
    check("현황판: 직원.json의 이름이 모두 보임(6명)", [p["name"] for p in people] == names, str([p.get("name") for p in people]))
    op = next((p for p in people if p["role"] == "operator"), {})
    check("현황판: 조작 직원이 맡은 일을 이름 옆에 보여 줌", op.get("task") == "TEST-3 윈사비스 조회", str(op))
    sys.path.insert(0, os.path.join(ROOT, "도구"))
    import importlib
    hb = importlib.import_module("현황판")
    check("현황판: 작업판 담당 칸에 이름을 써도 역할을 알아봄",
          hb.role_of(names[4]) == "reviewer" and hb.role_of("실무") == "worker" and hb.role_of(names[5]) == "operator")
    job = {"id": "T-9", "stage": "진행", "rows": [{"담당": names[3], "범위": "71~135번", "상태": "진행중"}]}
    st = hb.staff_state([job], [])
    seats = {p["name"]: p["task"] for p in hb.people_view(st)}
    check("현황판: 담당 칸에 적힌 실무 직원 자리에 일이 보임(다른 실무는 대기)",
          seats[names[3]] == "T-9 71~135번" and seats[names[2]] == "", str(seats))


def test_misc():
    r = run(["setup/setup.py", "--check"])
    check("설치 점검 도구 실행", r.returncode == 0, r.stderr[-300:])
    files = [os.path.join(ROOT, "도구", f) for f in os.listdir(os.path.join(ROOT, "도구")) if f.endswith(".py")]
    files += [os.path.join(ROOT, ".claude", "hooks", f) for f in os.listdir(os.path.join(ROOT, ".claude", "hooks")) if f.endswith(".py")]
    r = run(["-m", "py_compile", *files])
    check("모든 도구 문법", r.returncode == 0, r.stderr[-300:])
    for f in ("도구/메일감시_설정.json", ".claude/settings.json"):
        try:
            json.load(open(os.path.join(ROOT, f), encoding="utf-8"))
            check(f"설정 파일 형식: {f}", True)
        except Exception as e:
            check(f"설정 파일 형식: {f}", False, str(e))


if __name__ == "__main__":
    try:
        for t in (test_view_compare, test_board_and_case, test_process_map, test_mail_watch, test_send_with_approval, test_hooks, test_misc):
            try:
                t()
            except Exception as e:
                check(t.__name__, False, f"{type(e).__name__}: {e}")
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
    print(f"\n{sum(RESULTS)}/{len(RESULTS)} 통과")
    sys.exit(0 if all(RESULTS) else 1)
