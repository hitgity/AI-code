"""회사 PC 준비 도구. AI를 쓰지 않는다.

사용 (이 저장소 폴더에서)
  python setup/setup.py            설치: 필요한 파이썬 패키지 설치 → 메일 감시 등록(10분마다) → 점검
  python setup/setup.py --check    점검만: 무엇이 준비됐고 무엇이 빠졌는지
  python setup/setup.py --remove   메일 감시 등록 해제
setup.bat / check.bat 을 더블클릭해도 된다.
"""
import importlib
import json
import os
import platform
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TASK = "AI_office_mail_watch"
ENTRY = os.path.join(ROOT, ".claude", "hooks", "mail_watch_entry.py")
CONF = os.path.join(ROOT, "도구", "메일감시_설정.json")
PACKAGES = {"openpyxl": "openpyxl", "pptx": "python-pptx", "docx": "python-docx", "pypdf": "pypdf"}
if platform.system() == "Windows":
    PACKAGES["win32com"] = "pywin32"

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


def line(ok, name, note=""):
    print(f"[{'O' if ok else 'X'}] {name}" + (f" — {note}" if note else ""))
    return ok


def check():
    print(f"저장소 위치: {ROOT}\n")
    results = {}
    results["python"] = line(sys.version_info >= (3, 9), "파이썬", platform.python_version())
    missing = []
    for mod, pkg in PACKAGES.items():
        try:
            importlib.import_module(mod)
        except Exception:
            missing.append(pkg)
    results["packages"] = line(not missing, "파이썬 패키지", "모두 있음" if not missing else "없음: " + ", ".join(missing))

    if platform.system() == "Windows":
        try:
            import win32com.client
            ns = win32com.client.Dispatch("Outlook.Application").GetNamespace("MAPI")
            n = ns.GetDefaultFolder(6).Items.Count
            results["outlook"] = line(True, "클래식 아웃룩 연결", f"받은편지함 {n}통")
        except Exception as e:
            results["outlook"] = line(False, "클래식 아웃룩 연결",
                                      f"안 됨({type(e).__name__}). 새 아웃룩이면 웹메일 방식으로 씀")
        r = subprocess.run(["schtasks", "/Query", "/TN", TASK], capture_output=True)
        results["watch"] = line(r.returncode == 0, "메일 감시 등록(작업 스케줄러)", "10분마다" if r.returncode == 0 else "미등록")
    else:
        line(False, "클래식 아웃룩·작업 스케줄러", "윈도우가 아니라 점검 안 함")

    results["claude"] = line(bool(shutil.which("claude")), "Claude Code(선택)",
                             "있음 → 스케줄 메일이 오면 자동 처리 가능" if shutil.which("claude") else "없음 → 대화를 열 때 처리")
    results["git"] = line(bool(shutil.which("git")), "git(규칙 업데이트 받기용)")
    try:
        auto = json.load(open(CONF, encoding="utf-8")).get("claude_자동실행")
        line(True, "메일 자동 처리 설정", "켜짐" if auto else "꺼짐")
    except Exception as e:
        line(False, "메일 감시 설정 파일", str(e))
    print("\n크롬 확장(Claude in Chrome)과 데스크톱 앱 컴퓨터 사용은 여기서 점검할 수 없습니다. 첫 시험 때 확인합니다.")
    return results


def install():
    missing = []
    for mod, pkg in PACKAGES.items():
        try:
            importlib.import_module(mod)
        except Exception:
            missing.append(pkg)
    if missing:
        print("패키지 설치:", ", ".join(missing))
        subprocess.run([sys.executable, "-m", "pip", "install", *missing])
    if platform.system() == "Windows":
        exe_dir = os.path.dirname(sys.executable)
        pyw = os.path.join(exe_dir, "pythonw.exe")
        runner = pyw if os.path.isfile(pyw) else sys.executable
        r = subprocess.run(["schtasks", "/Create", "/SC", "MINUTE", "/MO", "10", "/TN", TASK,
                            "/TR", f'"{runner}" "{ENTRY}"', "/F"], capture_output=True, text=True)
        print("메일 감시 등록:", "완료(10분마다)" if r.returncode == 0 else f"실패 {r.stderr.strip()}")
    if shutil.which("claude"):
        print("Claude Code가 있습니다. 메일이 올 때 AI가 자동으로 처리하게 하려면 대표가 직접"
              " 도구/메일감시_설정.json 의 claude_자동실행 을 true 로 바꾸고,"
              " Claude Code에서 이 폴더의 도구 사용 권한을 정해 주세요(AI가 스스로 켜지 않음).")
    print()
    check()


def remove():
    r = subprocess.run(["schtasks", "/Delete", "/TN", TASK, "/F"], capture_output=True, text=True)
    print("메일 감시 해제:", "완료" if r.returncode == 0 else r.stderr.strip())


if __name__ == "__main__":
    os.chdir(ROOT)
    arg = sys.argv[1] if len(sys.argv) > 1 else ""
    {"--check": check, "--remove": remove}.get(arg, install)()
