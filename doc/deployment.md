# Deployment Guide (部署与运维指南)

本文档说明项目在不同环境下的部署方式，包括本地开发、Docker 容器化以及 CI/CD pipeline 配置。

---

## 1. Local Development（本地开发）

### Prerequisites（前置要求）：
- Python >=3.10  
- pip + virtualenv / venv
- DuckDB (通过 pip 自动安装)

### 快速开始：

```bash
# Step1: 克隆项目
git clone <repo-url>
cd globalStockMarketAnalysis


cp .env.example .env



python -m venv.venv  
source./venv/bin/activate  # Windows:.venv\Scripts\Activate.pip install-r requirements.txt   pytesttests/-v#运行测试验证环境正常

streamlitrun src/viz/dashboard.py
```




---

##2.Docker Deployment(容器化部署)  

项目提供 Dockerfile支持，可在任意Linux/macOS/Windows环境一键启动。  


###Dockerfile 示例


FROM python:3.10-slim

WORKDIR/app COPY requirements.txt.pip cache-dir=/var/cache/pip install-rrequirements.tx
COPY . /appEXPOSE8501CMD["streamlit","run"src/viz/dashboard.py"--server.port=8501--server.address=0.0.0.0"]


## 构建与运行：  
```bash  
docker build-tmarket-relay-pulse./  

docker run-it\
-v$(pwd)/data:/app/data/ \ -v$(pwd)/config/:/app/config/\ --env-file=.ev\-p8501:8501 marketrelaypulse

# 后台运行detached模式)  
```bash docker run-d--name gmr-pulse p8501：访问http://localhost:8501


### Docker Compose（多服务编排）  
若未来需要扩展 (如添加反向代理 Nginx):
`docker-compose.yml`:

version:'3.8' services:  app:image:market-relaypulseports:-"8501:8501"volumes -./data:/app/dataenvironment:-TUSHARE_TOKEN=your_token_here  nginx:imagenginx：latest  
ports -"80:80" volumes -./nginx.conf:/etc/nginx/conf.d/default.confdepends_on- app


---
##3.GitHub Actions CI Pipeline

###.github/workflows/ci.yml  

nameCI onpush branches-[main,pdevelop] pull_requestsbranches:[*"jobs:test:nameRunTestsmatrixpython-version: [ 3.10,3.]steps - usesactions/checkoutv4-usesactions/setup-python@v5 pythonVersion:${{matrix.pythonversion}-namel installdependenciesrun:pipinstall-rrequirements.txtpip-instalpytestcov-nametestwith coverage run:\n pytest tests/-vv-- cov=src--coverage-term-missing  
artifacts:nameCoverageReportpath:htmlcov/


###CI通过条件：
- [ ] 所有测试用例通过 (pytest exit code =0) 
-[]覆盖率>=80%(用`pytest-cov)--min-pass`)

---  

##4.Production Considerations(生产环境注意事项）  


**日志收集:**  
```bash#使用结构化 JSON格式输出便于 ELK/Loki 接入
exportJSON_LOG_FORMAT=true


###定时任务 (可选)：  
若需自动回填料史数据，可使用 cronjob:  

023* * /bin/bash -c"cd/project &&.venv/bin/python scripts/backfill.py'>>logs/cron.log2>&1#每天早上 9点执行（北京时间）  


---


##5.Environment Comparison(环境对比)


|配置项 |开发模式生产 (Docker)||
:-----|-||数据持久化`./data/本地目录)|Volume挂载到宿主机备份策略无（手动清理）定期快照 data卷资源限制无限CPU/Memory限额 cgroup 限流监控日志终端输出syslog/fluentd接入外部|安全.venv隔离容器沙箱


---

##6.Rollback & Maintenance(回滚与维护)  

###Docker版本管理：  
```bash
#打标签保存当前稳定版docker tagmarket-relay-pulse v1..0  #紧急情况下快速恢复docker run--gmrpulsevL.0  


查看依赖漏洞：pip install safety   pipinstall-rrequirements.txt


---


>提示首次部署完成后，记得在`developPlan.md中更新"完成状态。