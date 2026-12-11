# Project-scoped Windows runtime, sourced by legacy launchers.
$videoStorageRuntime = Join-Path 'D:\VideoStudio\output\legacy-runtime' (Split-Path $PSScriptRoot -Leaf)
$env:TEMP = Join-Path $videoStorageRuntime 'temp'
$env:TMP = $env:TEMP
$env:TMPDIR = $env:TEMP
New-Item -ItemType Directory -Path $env:TEMP -Force | Out-Null
$env:UV_CACHE_DIR = Join-Path $videoStorageRuntime 'cache\uv'
$env:PIP_CACHE_DIR = Join-Path $videoStorageRuntime 'cache\pip'
$env:npm_config_cache = Join-Path $videoStorageRuntime 'cache\npm'
$env:HF_HOME = Join-Path $videoStorageRuntime 'cache\huggingface'
$env:HF_HUB_CACHE = Join-Path $env:HF_HOME 'hub'
$env:TORCH_HOME = Join-Path $videoStorageRuntime 'cache\torch'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONPATH = $PSScriptRoot + [IO.Path]::PathSeparator + $env:PYTHONPATH
