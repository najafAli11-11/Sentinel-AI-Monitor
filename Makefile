PYTHON := python3
ifneq ("$(wildcard .venv/bin/python)","")
PYTHON := .venv/bin/python
else ifneq ("$(wildcard .venv/Scripts/python.exe)","")
PYTHON := .venv/Scripts/python.exe
endif

setup:
	python3 -m venv .venv
	python3 -c "import pathlib, subprocess; exe = next(p for p in (pathlib.Path('.venv/bin/python'), pathlib.Path('.venv/Scripts/python.exe')) if p.exists()); subprocess.check_call([str(exe), '-m', 'pip', 'install', '-r', 'requirements.txt'])"

build:
	g++ -std=c++17 -O2 -Wall -Wextra -pthread -o engine/sentinel_engine engine/sentinel_engine.cpp

run: build
	$(PYTHON) controller.py

dashboard:
	$(PYTHON) -m streamlit run dashboard.py

fault:
	$(PYTHON) cpu_hog.py

approve:
	$(PYTHON) -c "import controller; controller.request_approval()"

test:
	$(PYTHON) -m unittest discover -s tests -v

clean:
	$(PYTHON) -c "import pathlib, shutil; root = pathlib.Path('.'); files = [root / n for n in ('engine/sentinel_engine', 'engine/sentinel_engine.exe', 'state.json')]; files += [p for d in ('snapshots', 'logs', 'run') for p in (root / d).iterdir() if p.is_file() and p.name != '.gitkeep']; [p.unlink(missing_ok=True) for p in files]; [shutil.rmtree(p) for d in (root, root / 'agents', root / 'tests') for p in d.glob('__pycache__') if p.is_dir()]"
