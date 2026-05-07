# PIXXY AI Telegram Bot (Hugging Face + Render)

Telegram AI-агент, который использует Hugging Face Inference API и автоматически подключает бесплатные модели `text-generation`.

## 1) Подготовка

1. Создай бота в Telegram через BotFather.
2. Возьми Hugging Face token: https://huggingface.co/settings/tokens
3. Скопируй `.env.example` в `.env` и заполни:

```env
TELEGRAM_BOT_TOKEN=your_telegram_token
HF_TOKEN=your_hf_token
BOT_NAME=PIXXY AI
MAX_MODELS=25
REQUEST_TIMEOUT=80
```

## 2) Локальный запуск

```bash
pip install -r requirements.txt
python bot.py
```

## 3) Команды бота

- `/start` - помощь
- `/models` - список моделей
- `/use <номер>` - выбрать модель
- `/next` - следующая модель
- `/current` - текущая модель
- `/refresh` - обновить список моделей с HF

## 4) Деплой на Render

1. Залей проект в GitHub.
2. В Render: New + -> Blueprint.
3. Выбери репозиторий с `render.yaml`.
4. В Environment Variables укажи:
   - `TELEGRAM_BOT_TOKEN`
   - `HF_TOKEN`
5. Нажми Deploy.

Render поднимет `worker` и бот начнет polling Telegram.

## Важно

- Не храни токены в коде.
- Бесплатные модели на HF могут быть временно перегружены; в боте есть авто-переключение на следующую модель при ошибке.
