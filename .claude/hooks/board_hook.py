"""Claude Code 훅이 부르는 파일. 도구/현황판.py --hook 을 실행해 현황판을 다시 만든다.
(경로에 한글이 없어야 어느 셸에서도 잘 불리므로 이 파일을 따로 둔다. 실패해도 작업은 멈추지 않는다.)"""
import os
import runpy
import sys

root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
script = os.path.join(root, "도구", "현황판.py")
sys.argv = [script, "--hook"]
try:
    runpy.run_path(script, run_name="__main__")
except SystemExit:
    pass
except Exception as e:
    sys.stderr.write(f"board hook: {e}\n")
sys.exit(0)
