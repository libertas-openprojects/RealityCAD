FROM docker.io/library/python:3.11-bookworm
WORKDIR /workspace
COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt
COPY gmsh-*.whl ./
RUN python -m pip install --no-index --no-deps gmsh-*.whl
ENV PYTHONDONTWRITEBYTECODE=1
