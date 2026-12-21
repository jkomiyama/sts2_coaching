# Makes the Python environment of the AI (.venv, about 4 GB): Python 3.12 with PyTorch for NVIDIA GPUs, or -Cpu.
param([switch]$Cpu)
. "$PSScriptRoot\common.ps1"
$index = if ($Cpu) { 'https://download.pytorch.org/whl/cpu' } else { 'https://download.pytorch.org/whl/cu128' }
$venv = Join-Path $Root '.venv'; $python = Join-Path $venv 'Scripts\python.exe'
if (Get-Command uv -ErrorAction SilentlyContinue) {
    if (-not (Test-Path $python)) { Invoke-Checked 'uv venv' { uv venv --python 3.12 $venv } }
    Invoke-Checked 'uv pip install' { uv pip install -p $python -r "$PSScriptRoot\requirements.txt" --extra-index-url $index --index-strategy unsafe-best-match }
} else {
    if (-not (Test-Path $python)) { Invoke-Checked 'py -3.12 -m venv' { py -3.12 -m venv $venv } }
    Invoke-Checked 'pip install numpy' { & $python -m pip install 'numpy==2.5.5' }
    Invoke-Checked 'pip install torch' { & $python -m pip install 'torch==2.11.0' --index-url $index }
}
Invoke-Checked 'the test of PyTorch' { & $python -c "import torch; print('PyTorch', torch.__version__, '- GPU:', torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'none, the CPU is used')" }
