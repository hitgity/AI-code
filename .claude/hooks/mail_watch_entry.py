"""Windows 작업 스케줄러가 부르는 파일(경로에 한글이 없어야 안전해서 따로 둔다).
도구/메일감시.py 를 인자 그대로 실행한다."""
import os
import runpy
import sys

root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
script = os.path.join(root, "도구", "메일감시.py")
os.chdir(root)
sys.argv = [script] + sys.argv[1:]
runpy.run_path(script, run_name="__main__")
