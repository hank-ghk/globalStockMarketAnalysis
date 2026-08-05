# =============================================================================
# Global Market Relay Pulse - Package Init
# =============================================================================
"""统一环境变量加载入口（security.md 第 1 节规范）。

在项目启动时加载 .env 文件，保证任何 Provider 读取 os.getenv() 前环境变量已就绪。
"""
from pathlib import Path

from dotenv import load_dotenv

# 项目根目录（src/ 的上级）
ENV_PATH = Path(__file__).resolve().parent.parent / ".env"
if ENV_PATH.exists():
    load_dotenv(ENV_PATH, override=True)
