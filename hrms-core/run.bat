@echo off
REM One-step demo launcher (Windows). Needs Python 3.10+ ("py" launcher).
cd /d "%~dp0"
if not exist .venv ( py -3 -m venv .venv )
call .venv\Scripts\activate
pip install -q -r requirements.txt
python manage.py migrate -v0
python manage.py seed_demo || echo (demo data already present; use "python manage.py seed_demo --reset" for new passwords)
echo Open http://127.0.0.1:8000/
python manage.py runserver 127.0.0.1:8000
pause
