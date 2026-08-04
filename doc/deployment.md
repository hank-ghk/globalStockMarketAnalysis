# Deployment Guide (部署与运维指南)

本文档说明项目在不同环境下的部署方式，包括本地开发、Docker 容器化以及 CI/CD pipeline 配置。

---

## 1. Local Development（本地开发）

### 前置要求 (Prerequisites)
- Python >= 3.10
- pip + virtualenv / venv
- DuckDB（通过 pip 自动安装）

### 快速开始

```bash
# Step 1: 克隆项目
git clone <repo-url>
cd globalStockMarketAnalysis

# Step 2: 准备环境变量
cp .env.example .env

# Step 3: 创建虚拟环境并激活
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\Activate.ps1

# Step 4: 安装依赖
pip install -r requirements.txt

# Step 5: 运行测试验证环境正常
pytest tests/ -v

# Step 6: 启动 Dashboard
streamlit run src/viz/dashboard.py
```

---

## 2. Docker Deployment（容器化部署）

项目提供 Dockerfile 支持，可在任意 Linux/macOS/Windows 环境一键启动。

### Dockerfile

```dockerfile
FROM python:3.10-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . /app

EXPOSE 8501

CMD ["streamlit", "run", "src/viz/dashboard.py", "--server.port=8501", "--server.address=0.0.0.0"]
```

### 构建与运行

```bash
# 构建镜像
docker build -t market-relay-pulse .

# 运行（前台，挂载数据目录与配置，加载环境变量）
docker run -it \
  -v $(pwd)/data:/app/data \
  -v $(pwd)/config:/app/config \
  --env-file .env \
  -p 8501:8501 \
  market-relay-pulse

# 后台运行（detached 模式）
docker run -d --name gmr-pulse -p 8501:8501 market-relay-pulse

# 访问：http://localhost:8501
```

### Docker Compose（多服务编排）

若未来需要扩展（如添加反向代理 Nginx），使用 `docker-compose.yml`：

```yaml
version: '3.8'

services:
  app:
    image: market-relay-pulse
    ports:
      - "8501:8501"
    volumes:
      - ./data:/app/data
      - ./config:/app/config
    environment:
      - TUSHARE_TOKEN=${TUSHARE_TOKEN}
  nginx:
    image: nginx:latest
    ports:
      - "80:80"
    volumes:
      - ./nginx.conf:/etc/nginx/conf.d/default.conf
    depends_on:
      - app
```

---

## 3. GitHub Actions CI Pipeline

### `.github/workflows/ci.yml`

```yaml
name: CI

on:
  push:
    branches: [main, develop]
  pull_request:
    branches: ["*"]

jobs:
  test:
    name: Run Tests
    runs-on: ubuntu-latest
    strategy:
      matrix:
        python-version: ["3.10", "3.11"]

    steps:
      - uses: actions/checkout@v4

      - uses: actions/setup-python@v5
        with:
          python-version: ${{ matrix.python-version }}

      - name: Install dependencies
        run: |
          pip install -r requirements.txt
          pip install pytest pytest-cov

      - name: Test with coverage
        run: |
          pytest tests/ -vv --cov=src --cov-report=term-missing

      - name: Upload coverage report
        uses: actions/upload-artifact@v4
        with:
          name: CoverageReport
          path: htmlcov/
```

### CI 通过条件

- [ ] 所有测试用例通过（pytest exit code = 0）
- [ ] 覆盖率 >= 80%（使用 `pytest-cov` 的 `--cov` 输出核对，详见 `test-plan.md` 第 6 节）

---

## 4. Production Considerations（生产环境注意事项）

### 日志收集

```bash
# 使用结构化 JSON 格式输出，便于 ELK/Loki 接入（详见 technologyArchitecture.md 第 11 节）
export JSON_LOG_FORMAT=true
```

### 定时任务（可选）

若需自动回填历史数据或执行过期数据清理，可使用 cron：

```bash
# 每天北京时间 9 点执行历史数据回填
0 9 * * * /bin/bash -c "cd /path/to/project && .venv/bin/python scripts/backfill.py >> logs/cron.log 2>&1"

# 每天北京时间 3 点执行过期数据清理（分钟级数据 TTL，见 technologyArchitecture.md 第 4.4 节）
0 3 * * * /bin/bash -c "cd /path/to/project && .venv/bin/python scripts/cleanup.py >> logs/cleanup.log 2>&1"
```

---

## 5. Environment Comparison（环境对比）

| 配置项 | 开发模式 | 生产 (Docker) |
| :--- | :--- | :--- |
| 数据持久化 | `./data/`（本地目录） | Volume 挂载到宿主机 |
| 备份策略 | 无（手动清理） | 定期快照 data 卷 |
| 资源限制 | 无限 | CPU/Memory 限额（cgroup 限流） |
| 监控 | 日志终端输出 | syslog/fluentd 接入外部 |
| 安全 | .venv 隔离 | 容器沙箱 |

---

## 6. Rollback & Maintenance（回滚与维护）

### Docker 版本管理

```bash
# 打标签保存当前稳定版
docker tag market-relay-pulse market-relay-pulse:v1.0

# 紧急情况下快速恢复
docker run -d --name gmr-pulse-v1.0 -p 8501:8501 market-relay-pulse:v1.0
```

### 依赖漏洞检查

```bash
pip install safety
safety check -r requirements.txt
```

---

> **提示**：首次部署完成后，记得在 `developPlan.md` 中更新"完成状态"。
