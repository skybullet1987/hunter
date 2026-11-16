@echo off
title Dominus - Save API Keys to Finland VM (.env)
ssh -t kraken-finland "/home/skybullet1987/quant_pipeline/venv/bin/python3 /home/skybullet1987/quant_pipeline/scripts/set_finland_api_keys.py"
echo.
pause
