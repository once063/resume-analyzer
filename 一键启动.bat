@echo off
cd /d "%~dp0"
echo ============================================
echo   AI Resume Analyzer - One Click Start
echo ============================================
echo.
echo [1/2] Installing dependencies, please wait...
pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
echo.
echo [2/2] Starting server...
echo.
echo   Open this URL in your browser:
echo   http://localhost:5000
echo.
echo   Keep this window open. Close it to stop.
echo ============================================
echo.
start "" http://localhost:5000
python app.py
pause
