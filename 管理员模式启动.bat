@echo off
powershell -Command "Start-Process -FilePath 'pythonw' -ArgumentList '\"%~dp0main.py\"' -WorkingDirectory '%~dp0' -Verb RunAs"
