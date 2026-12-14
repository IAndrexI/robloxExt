@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Creating virtual environment and installing base dependencies...
    python -m venv .venv
    ".venv\Scripts\pip.exe" install -r requirements.txt
)

echo Installing PyTorch CUDA 12.8 + Hugging Face Qwen3-VL GPU stack...
".venv\Scripts\pip.exe" install -r requirements-gpu.txt
echo.
".venv\Scripts\python.exe" -c "import torch, transformers, bitsandbytes; print('PyTorch:', torch.__version__, '| CUDA:', torch.cuda.is_available(), '| GPU:', torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'None', '| transformers:', transformers.__version__, '| bnb:', bitsandbytes.__version__)"
pause
