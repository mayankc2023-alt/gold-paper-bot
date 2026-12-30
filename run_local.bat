@echo off
REM Optional: run the paper bot on your own Windows PC instead of GitHub (needs Python 3.13).
REM First time only:  py -3.13 -m pip install -r requirements.txt
cd /d %~dp0
py -3.13 bot\run_paper.py
