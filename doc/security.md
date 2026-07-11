# Security & Privacy Considerations (安全与隐私指南)

本文档定义项目中的敏感信息管理、数据安全及部署安全注意事项。**纯 AI 开发场景下，AI agent 在实现任何涉及凭证/密钥的代码时也必须遵守本规范**。

---

## 1. API Keys 管理

### 核心原则：永远不要硬编码！

**错误示范 (绝对禁止)：**
```python
import tushare as ts
ts.set_token("abc123xyz_hardcoded_token")   # 密钥直接写在代码里!

class YFinanceProvider:
    API_KEY = "my_secret_key"               # 类属性硬编码
```

**正确做法：环境变量 + dotenv**

环境配置加载入口（src/__init__.py）：
```python
from pathlib import Path
from dotenv import load_dotenv

# 在项目启动时统一加载 .env 文件
ENV_PATH = Path(__file__).resolve().parent.parent / ".env"
if ENV_PATH.exists():
    load_dotenv(ENV_PATH, override=True)
```

读取环境变量（src/providers/tushare_provider.py）：
```python
import os
from src.exceptions import ConfigError


class TushareProvider(DataProvider):
    name: str = "tushare"

    def __init__(self):
        token = os.getenv("TUSHARE_TOKEN")
        if not token:
            raise ConfigError(
                "TushareProvider requires TUSHARE_TOKEN env var",
                hint="Set TUSHARE_TOKEN in .env or environment variables"
            )
        import tushare as ts
        ts.set_token(token)
```

---

## 2. gitignore 配置（防止敏感文件泄露）

项目根目录的 `.gitignore` **必须包含**以下内容：

```text
# Environment files with secrets
.env                      # 真实密钥 (AI agent 实现时主动创建此文件)
.env.local               # 本地专用环境变量  

# Data cache (大文件或可能含敏感信息)
data/                   # DuckDB + Parquet，避免提交大二进制文件
*.db                  # SQLite/DuckDB 数据库  
*.parquet             # 缓存数据
  
# Logs (may expose API responses)
logs/*.log       
tmp/                    

__pycache__/
```

**AI Agent 自检清单（每次 session）：**
- [ ] 检查代码中是否有 `token=`, `api_key=`, `password` 等字符串硬编码痕迹  
- [ ] `.env.example` 应仅包含键名和空值，不包含真实密钥
- [ ] `.gitignore` 已配置正确

---

## 3. Logging（日志安全）

所有 Provider 层的请求/响应日志必须脱敏：

**错误示范：**
```python
logger.debug(f"Request headers: {headers}")   # 可能泄露 Authorization!
```

**正确做法：**
```python
def sanitize_headers(headers: dict) -> dict:    
    """移除敏感字段"""
    SAFE_HEADERS = {"authorization", "api-key", "x-api-key"} 
    return {k: "***REDACTED***" if k.lower() in SAFE_HEADERS else v for k, v in headers.items()}

logger.debug(f"Request headers (sanitized): {sanitize_headers(headers)}")
```

---

## 4. Data Storage（数据存储安全）

**本地缓存文件权限控制：**
```bash
# 仅允许当前用户读写 data 目录
chmod -R u+rwx data/  
chmod go-rwx data/

# 密钥文件最严格权限
chmod 600 .env
```

---

## 5. Network Security（网络安全）

### Timeout Policy (防止请求挂起导致资源耗尽)：

```python
import requests  
from src.exceptions import ProviderError  


class YFinanceProvider: 
    REQUEST_TIMEOUT = (5, 10)   # connect_timeout=5s，read_timeout=10    

def fetch_data(self):        
try: response =session.get(url, timeout=self.REQUEST_TIMEOUT)       
except requests.Timeout as e
raise ProviderError(f"yfinance request timed out", context={ "error": str(e), })

### Rate Limiting (避免触发限流或被封禁)：


由 `src/providers/middleware.py`中的 rate_limited装饰器强制执行。

---  


## 6. Security Checklist（安全检查清单） 

**AI Agent在每次提交前自查：**
- [ ] grep -rn "token.*=" src/ （排除注释，检查无硬编码密钥） 
- [ ] cat .gitignore | grep ".env" (.env已加入.gitignore)
- [ ] 查看所有 logger.debug()输出是否含 token (日志脱敏)
- [ ] pytest tests/test_config.py（环境变量加载正常）

---


## 7. Incident Response（事件响应） 

**发现 API Key泄露时：**
1. **立即旋转密钥**:前往 tushare.pro 等站点重置 Token  
2. **审计日志**:检查是否有异常访问记录  
3. **更新.env文件**:填入新的凭证   
4. **通知协作方**:若涉及共享项目，告知其他成员


---

## 8. AI Code Generation Safety（AI生成代码安全） 

**AI agent在执行任务时遵守：**  
- [ ] 不创建包含真实密钥的示例代码
- [ ] 不在 git commit message中泄露敏感信息  
- [ ] 对第三方依赖的版本进行确认（避免已知的漏洞版本）  


---

> **补充说明**:本文档与 `AGENTS.md`第9条"禁止硬编码密钥"相呼应。在 Task5.3（TushareProvider)阶段，AI agent必须实现上述环境变量读取机制后继续开发。