FROM python:3.13-slim
WORKDIR /stub
COPY app.py route.json ./
USER nobody
EXPOSE 8080
CMD ["python", "app.py"]
