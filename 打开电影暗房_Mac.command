#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

if ! command -v python3 >/dev/null 2>&1; then
  echo "未检测到 Python 3。请先前往 https://www.python.org/downloads/ 安装 Python 3.10 或更高版本后重试。"
  read -r -p "按回车键关闭窗口..."
  exit 1
fi

echo "正在启动本地电影暗房并自动打开浏览器……"
python3 studio.py serve --open
