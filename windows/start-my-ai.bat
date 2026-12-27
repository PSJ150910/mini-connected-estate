@echo off
rem Opens the door to my own AI, so the website can use it (Module 11). See docs\journal-module-11.md
rem To start it by itself with Windows: press Windows+R, type  shell:startup  and put a copy of this file there.
title My own AI - leave this window open
:again
wsl -e bash -lc "cd ~/projects/mini-connected-estate && uv run --group voice python src/home_ai.py"
echo.
echo It stopped. It starts again in 30 seconds. Close this window if you do not want that.
timeout /t 30 /nobreak >nul
goto again
