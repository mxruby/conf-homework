@echo off
chcp 65001 > nul
python src\main.py examples\game_server.conf
python src\main.py examples\library.conf
exit
