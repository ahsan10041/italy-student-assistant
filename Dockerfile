FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 HF_HOME=/models
WORKDIR /app

RUN pip install torch --index-url https://download.pytorch.org/whl/cpu
COPY pyproject.toml ./
COPY assistant ./assistant
RUN pip install ".[models]"

RUN useradd --create-home app && mkdir /models && chown app /models
USER app

EXPOSE 8000
CMD ["assistant", "serve"]
