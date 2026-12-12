#!/bin/zsh
set -euo pipefail
cd "${0:A:h}"
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
export UV_PYTHON_DOWNLOADS=never

# 只从本机选择已安装的正式版 CPython，排除预览版及自由线程版。
python_path=$(uv python list --only-installed --output-format json | python3 -c '
import json, sys
installed = [p for p in json.load(sys.stdin) if p["implementation"] == "cpython"
             and p["variant"] == "default" and p["version"].replace(".", "").isdigit()]
print(max(installed, key=lambda p: tuple(map(int, p["version"].split("."))))["path"])
')
version=$("$python_path" -c 'import platform; print(platform.python_version())')
env_dir=.venv
if [[ -d $env_dir && $(cat "$env_dir/pyvenv.cfg" 2>/dev/null) != *"version_info = $version"* ]]; then
    env_dir=".venv-$version"
fi
if [[ ! -x "$env_dir/bin/python" ]]; then
    uv venv --python "$python_path" "$env_dir"
fi
uv pip install --python "$env_dir/bin/python" --link-mode=copy -r requirements.txt
exec "$env_dir/bin/python" musicdownload.py
