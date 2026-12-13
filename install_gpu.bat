@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Creating virtual environment and installing base dependencies...
    python -m venv .venv
    ".venv\Scripts\pip.exe" install -r requirements.txt
)

echo Installing PyTorch with NVIDIA CUDA 12.8 GPU support...
".venv\Scripts\pip.exe" install -r requirements-gpu.txt
echo.
".venv\Scripts\python.exe" -c "import torch; print('PyTorch:', torch.__version__, '| CUDA available:', torch.cuda.is_available(), '| GPU:', torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'None')"
pause
