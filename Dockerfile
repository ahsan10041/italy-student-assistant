FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

COPY pyproject.toml ./
COPY assistant ./assistant
RUN pip install .

RUN useradd --create-home app
USER app

EXPOSE 8000
CMD ["assistant", "serve"]
