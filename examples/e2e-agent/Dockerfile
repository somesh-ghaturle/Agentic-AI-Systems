FROM python:3.11-slim@sha256:460ebf263e489b10d56154d7e3f4380623a3dbbb28c1c71d49a0a9766864801d
WORKDIR /app
COPY . .
RUN python -m pip install --upgrade pip && pip install -r requirements.txt

# Non-root. The app writes its audit log and provenance files into its own directory, so
# the working tree has to be owned by the user that runs it.
RUN useradd --create-home --uid 10001 appuser && chown -R appuser:appuser /app
USER appuser

CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]
