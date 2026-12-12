"""클래식 아웃룩 메일을 직접 다루는 도구. AI를 쓰지 않으므로 토큰이 들지 않는다.
(새 아웃룩은 이런 연결(COM)을 지원하지 않아 쓸 수 없다 → 웹메일로 처리)

사용
  python 도구/메일감시.py                    새 스케줄 변경 메일 확인 1회(작업 스케줄러가 10분마다 부름)
  python 도구/메일감시.py --목록 20          받은편지함 최근 20통(받은 시각 | 보낸 사람 | 제목 | ID 앞부분)
  python 도구/메일감시.py --읽기 <ID>        메일 한 통 본문 보기(ID는 --목록의 전체 ID)
  python 도구/메일감시.py --찾기 단어 [일수]  최근 며칠 메일 중 제목·보낸 사람에 단어가 든 것
  python 도구/메일감시.py --초안 초안.json   임시보관함에 초안 저장 후 초안 ID 출력(보내지 않음)
  python 도구/메일감시.py --보내기 <초안ID> --승인 "<작업번호> <대표 승인 시각>"
                                             대표가 대화에서 승인한 초안만 보낸다. 발송 기록을 남긴다.

초안.json 예
  {"답장할_메일": "<원본 메일 ID 또는 빈칸>", "받는사람": "a@b.com; c@d.com", "참조": "",
   "제목": "(새 메일일 때)", "본문": "안녕하세요 ...", "첨부": ["작업물/1214-1/결과/PL.xlsx"]}
"""
import datetime as dt
import html
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.environ.get("AI_OFFICE_WORK") or os.path.join(ROOT, "작업물")
CONF = os.path.join(ROOT, "도구", "메일감시_설정.json")
STATE = os.path.join(WORK, "메일감시_상태.json")
SENT_LOG = os.path.join(WORK, "발송기록.jsonl")
ACT_LOG = os.path.join(WORK, "활동.jsonl")
BOARD_TEMPLATE = os.path.join(ROOT, "양식", "작업판.md")

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


# ---------- 아웃룩 연결 ----------
def outlook():
    try:
        import win32com.client  # pip install pywin32
    except ImportError:
        sys.exit("pywin32가 없습니다. 회사 PC에서 'pip install pywin32'를 먼저 실행하세요.")
    try:
        app = win32com.client.Dispatch("Outlook.Application")
        return app, app.GetNamespace("MAPI")
    except Exception as e:
        sys.exit(f"클래식 아웃룩에 연결하지 못했습니다(새 아웃룩이거나 아웃룩이 설치되지 않음): {e}")


def naive(t):
    """아웃룩 시각(pywintypes)을 시간대 없는 보통 시각으로 바꾼다."""
    return dt.datetime(t.year, t.month, t.day, t.hour, t.minute, t.second)


def recent_mails(ns, hours):
    inbox = ns.GetDefaultFolder(6)  # 받은편지함
    items = inbox.Items
    items.Sort("[ReceivedTime]", True)  # 최신 순
    cutoff = dt.datetime.now() - dt.timedelta(hours=hours)
    for it in items:
        try:
            if it.Class != 43:  # 메일만
                continue
            rt = naive(it.ReceivedTime)
        except Exception:
            continue
        if rt < cutoff:
            break
        yield it, rt


def sender_of(it):
    name = getattr(it, "SenderName", "") or ""
    addr = getattr(it, "SenderEmailAddress", "") or ""
    return f"{name} <{addr}>" if addr and addr not in name else name


# ---------- 기록 ----------
def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def append_jsonl(path, item):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(item, ensure_ascii=False) + "\n")


def now_iso():
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def next_job_id():
    today = dt.datetime.now().strftime("%m%d")
    nums = [int(m.group(1)) for n in (os.listdir(WORK) if os.path.isdir(WORK) else [])
            for m in [re.match(rf"^{today}-(\d+)$", n)] if m]
    return f"{today}-{max(nums, default=0) + 1}"


def safe_name(s, n=40):
    s = re.sub(r"[^0-9A-Za-z가-힣 ._-]", "", s or "").strip()
    return (s[:n] or "메일").replace(" ", "_")


def refresh_board():
    try:
        subprocess.run([sys.executable, os.path.join(ROOT, "도구", "현황판.py")],
                       cwd=ROOT, capture_output=True, timeout=60)
    except Exception:
        pass


# ---------- 새 스케줄 변경 메일 확인 ----------
def matches(conf, subject, sender):
    s, f = (subject or "").lower(), (sender or "").lower()
    if not any(k.lower() in s for k in conf.get("제목_포함", [])):
        return False
    senders = conf.get("보낸사람_포함", [])
    return not senders or any(k.lower() in f for k in senders)


def related_cases(text):
    """건 체크리스트 중 배 이름·항차나 부킹번호가 메일에 나오는 것(AI 없이 글자 비교)."""
    d = os.path.join(WORK, "건")
    hits = []
    low = (text or "").lower()
    for name in (sorted(os.listdir(d)) if os.path.isdir(d) else []):
        if not name.endswith(".md"):
            continue
        body = open(os.path.join(d, name), encoding="utf-8").read()
        for label in ("배 이름·항차", "부킹번호(BKG)"):
            m = re.search(rf"^- {re.escape(label)}:\s*(.+)$", body, re.M)
            val = (m.group(1).strip() if m else "")
            if len(val) >= 4 and val.lower() in low:
                hits.append(f"작업물/건/{name} ({label} {val})")
                break
    return hits


def open_job(it, rt, sender):
    job = next_job_id()
    folder = os.path.join(WORK, job)
    os.makedirs(os.path.join(folder, "원본"), exist_ok=True)
    body = it.Body or ""
    with open(os.path.join(folder, "원본", "메일.txt"), "w", encoding="utf-8") as f:
        f.write(f"받은 시각: {rt:%Y-%m-%d %H:%M}\n보낸 사람: {sender}\n제목: {it.Subject}\n메일 ID: {it.EntryID}\n\n{body}")
    for i in range(1, it.Attachments.Count + 1):
        att = it.Attachments.Item(i)
        try:
            att.SaveAsFile(os.path.join(folder, "원본", safe_name(att.FileName, 80)))
        except Exception:
            pass
    board = open(BOARD_TEMPLATE, encoding="utf-8").read()
    board = (board.replace("[MMDD-N] 제목", f"[{job}] 스케줄 변경 메일: {safe_name(it.Subject, 50).replace('_', ' ')}")
                  .replace("- 상태: 진행중 / 승인대기 / 완료 / 반려", "- 상태: 진행중")
                  .replace("- 요청:", "- 요청: 메일감시가 찾은 스케줄 변경 메일 처리(자동 접수)")
                  .replace("- 업무카드:", "- 업무카드: 업무카드/스케줄변동.md")
                  .replace("- 원본:", f"- 원본: 작업물/{job}/원본/메일.txt"))
    hits = related_cases(f"{it.Subject}\n{body}")
    board = board.replace("## 실무 메모\n", "## 실무 메모\n" + (
        "- 관련 건 후보(메일감시가 글자로 찾음): " + "; ".join(hits) + "\n" if hits
        else "- 관련 건 후보: 못 찾음(배 이름·부킹번호가 건 체크리스트에 없음)\n"), 1)
    with open(os.path.join(folder, "작업판.md"), "w", encoding="utf-8") as f:
        f.write(board)
    with open(os.path.join(WORK, "작업목록.md"), "a", encoding="utf-8") as f:
        f.write(f"{job} | 스케줄 변경 메일: {it.Subject} | 진행중\n")
    append_jsonl(ACT_LOG, {"t": now_iso(), "who": "lead", "what": "act",
                           "text": f"{job} 스케줄 변경 메일 접수", "id": ""})
    return job


def watch():
    conf = load_json(CONF, {})
    state = load_json(STATE, {"처리한_메일": []})
    done = set(state["처리한_메일"])
    _, ns = outlook()
    new_jobs = []
    for it, rt in recent_mails(ns, conf.get("확인_범위_시간", 48)):
        if it.EntryID in done:
            continue
        sender = sender_of(it)
        if matches(conf, it.Subject, sender):
            new_jobs.append(open_job(it, rt, sender))
        done.add(it.EntryID)
    state["처리한_메일"] = list(done)[-2000:]
    state["마지막_확인"] = now_iso()
    save_json(STATE, state)
    if new_jobs:
        refresh_board()
        print("새 스케줄 변경 메일:", ", ".join(new_jobs))
        if conf.get("claude_자동실행"):
            for job in new_jobs:
                cmd = conf["claude_명령"].replace("{작업번호}", job)
                subprocess.Popen(cmd, cwd=ROOT, shell=True)
    else:
        print("새 스케줄 변경 메일 없음")


# ---------- 조회 ----------
def list_mails(n):
    _, ns = outlook()
    for i, (it, rt) in enumerate(recent_mails(ns, 24 * 30)):
        if i >= n:
            break
        print(f"{rt:%m-%d %H:%M} | {sender_of(it)[:40]} | {it.Subject} | {it.EntryID}")


def read_mail(entry_id):
    _, ns = outlook()
    it = ns.GetItemFromID(entry_id)
    print(f"받은 시각: {naive(it.ReceivedTime):%Y-%m-%d %H:%M}\n보낸 사람: {sender_of(it)}\n받는 사람: {it.To}\n참조: {it.CC}\n제목: {it.Subject}")
    names = [it.Attachments.Item(i).FileName for i in range(1, it.Attachments.Count + 1)]
    if names:
        print("첨부:", ", ".join(names))
    print()
    print((it.Body or "")[:8000])


def find_mails(word, days):
    _, ns = outlook()
    w = word.lower()
    for it, rt in recent_mails(ns, 24 * days):
        if w in (it.Subject or "").lower() or w in sender_of(it).lower():
            print(f"{rt:%m-%d %H:%M} | {sender_of(it)[:40]} | {it.Subject} | {it.EntryID}")


# ---------- 초안·보내기 ----------
def make_draft(path):
    d = load_json(path, None)
    if not d:
        sys.exit(f"초안 파일을 읽지 못했습니다: {path}")
    app, ns = outlook()
    body_html = html.escape(d.get("본문", "")).replace("\n", "<br>")
    if d.get("답장할_메일"):
        orig = ns.GetItemFromID(d["답장할_메일"])
        mail = orig.ReplyAll() if d.get("전체답장", True) else orig.Reply()
        mail.HTMLBody = f"<div>{body_html}</div><br>" + mail.HTMLBody
        if d.get("제목"):
            mail.Subject = d["제목"]
    else:
        mail = app.CreateItem(0)
        mail.Subject = d.get("제목", "")
        mail.HTMLBody = f"<div>{body_html}</div>"
    if d.get("받는사람"):
        mail.To = d["받는사람"]
    if d.get("참조"):
        mail.CC = d["참조"]
    for a in d.get("첨부", []):
        p = a if os.path.isabs(a) else os.path.join(ROOT, a)
        if not os.path.isfile(p):
            sys.exit(f"첨부 파일이 없습니다: {a}")
        mail.Attachments.Add(p)
    mail.Save()  # 임시보관함에 저장(보내지 않음)
    print(f"초안 저장됨 | 받는 사람: {mail.To} | 참조: {mail.CC} | 제목: {mail.Subject}")
    print(f"초안ID: {mail.EntryID}")


def send_draft(entry_id, approval):
    if not approval or len(approval.strip()) < 6:
        sys.exit("--승인 \"<작업번호> <대표 승인 시각>\"이 없으면 보내지 않습니다.")
    _, ns = outlook()
    mail = ns.GetItemFromID(entry_id)
    if getattr(mail, "Sent", False):
        sys.exit("이미 보낸 메일입니다.")
    info = {"t": now_iso(), "승인": approval.strip(), "받는사람": mail.To, "참조": mail.CC,
            "제목": mail.Subject, "첨부": [mail.Attachments.Item(i).FileName for i in range(1, mail.Attachments.Count + 1)]}
    mail.Send()
    append_jsonl(SENT_LOG, info)
    append_jsonl(ACT_LOG, {"t": info["t"], "who": "lead", "what": "act",
                           "text": f"메일 보냄: {info['제목'][:30]}", "id": ""})
    refresh_board()
    print(f"보냄 | 받는 사람: {info['받는사람']} | 제목: {info['제목']}")


def main():
    a = sys.argv[1:]
    if not a:
        watch()
    elif a[0] == "--목록":
        list_mails(int(a[1]) if len(a) > 1 else 20)
    elif a[0] == "--읽기" and len(a) > 1:
        read_mail(a[1])
    elif a[0] == "--찾기" and len(a) > 1:
        find_mails(a[1], int(a[2]) if len(a) > 2 else 14)
    elif a[0] == "--초안" and len(a) > 1:
        make_draft(a[1])
    elif a[0] == "--보내기" and len(a) > 1:
        approval = a[a.index("--승인") + 1] if "--승인" in a and a.index("--승인") + 1 < len(a) else ""
        send_draft(a[1], approval)
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
