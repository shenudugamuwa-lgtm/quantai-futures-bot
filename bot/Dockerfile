FROM python:3.11-slim

WORKDIR /app
COPY . .

RUN pip install --no-cache-dir -r requirements.txt

EXPOSE 7860

CMD ["sh", "-c", "python bot/live_bot.py & streamlit run bot/dashboard.py --server.port 7860 --server.address 0.0.0.0"]
