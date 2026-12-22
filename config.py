"""项目配置：所有可调整的环境变量集中在这里读取。"""
import os
import secrets

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# 轻量读取 .env（不引入额外依赖），已存在的环境变量优先
_env_path = os.path.join(BASE_DIR, ".env")
if os.path.isfile(_env_path):
    with open(_env_path, "r", encoding="utf-8") as _f:
        for _line in _f:
            _line = _line.strip()
            if not _line or _line.startswith("#") or "=" not in _line:
                continue
            _k, _v = _line.split("=", 1)
            os.environ.setdefault(_k.strip(), _v.strip().strip("\"'"))

# 文件上传与数据库
UPLOAD_FOLDER = os.path.join(BASE_DIR, "uploads")
DATABASE = os.path.join(BASE_DIR, "instance", "resume_analyzer.db")
MAX_CONTENT_LENGTH = 5 * 1024 * 1024  # 单个请求最大 5MB
ALLOWED_EXTENSIONS = {"txt", "pdf", "docx"}

# Flask：未配置时每次启动随机生成，避免部署后还用固定弱密钥
SECRET_KEY = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"

# OpenAI 兼容大模型接口
LLM_BASE_URL = os.environ.get("LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/")
LLM_API_KEY = os.environ.get("LLM_API_KEY", "")
LLM_MODEL = os.environ.get("LLM_MODEL", "gpt-4o-mini")
LLM_TIMEOUT = int(os.environ.get("LLM_TIMEOUT", "60"))

# LLM_MOCK 取值：auto（默认，没填密钥就自动用演示模式）、true、false
LLM_MOCK = os.environ.get("LLM_MOCK", "auto").strip().lower()


def use_mock_llm() -> bool:
    """判断是否使用演示模式。"""
    if LLM_MOCK in ("1", "true", "yes", "on"):
        return True
    if LLM_MOCK in ("0", "false", "no", "off"):
        if not LLM_API_KEY:
            raise RuntimeError("已关闭演示模式，但 LLM_API_KEY 未配置。")
        return False
    return not bool(LLM_API_KEY)
