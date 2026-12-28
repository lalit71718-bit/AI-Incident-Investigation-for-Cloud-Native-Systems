FROM aegis-lab-shop
COPY VERSION app.py payment.py ./
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8080", "--no-access-log"]
