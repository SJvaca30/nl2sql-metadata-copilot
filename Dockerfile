# NL2SQL 메타데이터 코파일럿 — Azure Container Apps 용 이미지
# 1단계(build): 의존성 설치 + 원본 CSV 받기 + 코드 이름 DW(SQLite) 만들기
# 2단계(runtime): 실행에 필요한 것만 복사, 루트가 아닌 사용자로 실행
FROM python:3.12-slim AS build
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates && rm -rf /var/lib/apt/lists/*
COPY requirements-app.txt .
RUN python -m venv /venv && /venv/bin/pip install --no-cache-dir -r requirements-app.txt
COPY scripts/ scripts/
COPY evals/gold_catalog.json evals/
RUN bash scripts/fetch_data.sh && /venv/bin/python scripts/build_db.py && rm -rf data/raw

FROM python:3.12-slim AS runtime
RUN useradd --create-home --uid 10001 app
WORKDIR /app
COPY --from=build /venv /venv
COPY --from=build /app/data/awdw_coded.sqlite data/
COPY copilot/ copilot/
COPY app/ app/
COPY catalog/ catalog/
COPY evals/*.json evals/*.jsonl evals/
RUN chown -R app:app /app
USER app
ENV PATH=/venv/bin:$PATH PYTHONUNBUFFERED=1 COPILOT_LLM=azure COPILOT_PUBLIC_DEMO=1
EXPOSE 8501
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8501/_stcore/health', timeout=4).status == 200 else 1)"
CMD ["streamlit", "run", "app/app.py", "--server.port=8501", "--server.address=0.0.0.0", "--server.headless=true", "--browser.gatherUsageStats=false"]
