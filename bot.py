import asyncio
import logging
import os
from dataclasses import dataclass
from typing import List

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import Message
from dotenv import load_dotenv
from huggingface_hub import InferenceClient
from huggingface_hub.hf_api import HfApi

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("pixxy-ai")


@dataclass
class ModelEntry:
    model_id: str
    likes: int = 0
    downloads: int = 0


class ModelRegistry:
    def __init__(self, hf_token: str | None, limit: int = 25):
        self.api = HfApi(token=hf_token)
        self.limit = limit
        self.models: List[ModelEntry] = []
        self.current_idx = 0

        # Fallback list if API filtering returns too few models.
        self.fallback_models = [
            "Qwen/Qwen2.5-7B-Instruct",
            "Qwen/Qwen2.5-3B-Instruct",
            "Qwen/Qwen2.5-1.5B-Instruct",
            "Qwen/Qwen2.5-0.5B-Instruct",
            "TinyLlama/TinyLlama-1.1B-Chat-v1.0",
            "mistralai/Mistral-7B-Instruct-v0.2",
            "meta-llama/Llama-3.2-1B-Instruct",
        ]

    async def refresh(self) -> None:
        # list_models is blocking, so run in a thread.
        models = await asyncio.to_thread(self._fetch_models)
        if not models:
            models = [ModelEntry(model_id=m) for m in self.fallback_models]
        self.models = models[: self.limit]
        self.current_idx = 0
        logger.info("Loaded %s models", len(self.models))

    def _fetch_models(self) -> List[ModelEntry]:
        collected: List[ModelEntry] = []
        for m in self.api.list_models(
            task="text-generation",
            sort="downloads",
            direction=-1,
            limit=200,
            full=True,
        ):
            if getattr(m, "gated", False):
                continue
            if getattr(m, "private", False):
                continue
            mid = (m.id or "").lower()
            if any(x in mid for x in ["gguf", "awq", "gptq", "uncensored"]):
                continue
            likes = int(getattr(m, "likes", 0) or 0)
            downloads = int(getattr(m, "downloads", 0) or 0)
            collected.append(ModelEntry(model_id=m.id, likes=likes, downloads=downloads))
            if len(collected) >= self.limit:
                break
        return collected

    def current_model(self) -> str:
        return self.models[self.current_idx].model_id

    def next_model(self) -> str:
        self.current_idx = (self.current_idx + 1) % len(self.models)
        return self.current_model()

    def model_list_text(self) -> str:
        rows = []
        for i, m in enumerate(self.models, start=1):
            marker = " <- current" if (i - 1) == self.current_idx else ""
            rows.append(f"{i}. {m.model_id}{marker}")
        return "\n".join(rows)


class PixxyAgent:
    def __init__(self, hf_token: str | None, timeout: int = 80):
        self.client = InferenceClient(token=hf_token, timeout=timeout)

    async def answer(self, model_id: str, text: str) -> str:
        messages = [
            {
                "role": "system",
                "content": "You are PIXXY AI, a concise and helpful Telegram assistant.",
            },
            {"role": "user", "content": text},
        ]

        def _call() -> str:
            output = self.client.chat.completions.create(
                model=model_id,
                messages=messages,
                max_tokens=700,
                temperature=0.7,
            )
            return output.choices[0].message.content or ""

        return await asyncio.to_thread(_call)


async def main() -> None:
    tg_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    hf_token = os.getenv("HF_TOKEN", "").strip() or None
    max_models = int(os.getenv("MAX_MODELS", "25"))
    timeout = int(os.getenv("REQUEST_TIMEOUT", "80"))

    if not tg_token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is required")

    bot = Bot(token=tg_token)
    dp = Dispatcher()

    registry = ModelRegistry(hf_token=hf_token, limit=max_models)
    await registry.refresh()

    agent = PixxyAgent(hf_token=hf_token, timeout=timeout)

    @dp.message(Command("start"))
    async def start_handler(message: Message) -> None:
        await message.answer(
            "PIXXY AI online.\n\n"
            "Команды:\n"
            "/models - список подключённых бесплатных моделей\n"
            "/use <номер> - выбрать модель\n"
            "/next - переключиться на следующую модель\n"
            "/refresh - обновить список моделей с Hugging Face\n"
            "/current - текущая модель\n\n"
            "Просто отправь текст, и я отвечу через выбранную модель."
        )

    @dp.message(Command("models"))
    async def models_handler(message: Message) -> None:
        await message.answer(registry.model_list_text())

    @dp.message(Command("current"))
    async def current_handler(message: Message) -> None:
        await message.answer(f"Текущая модель: {registry.current_model()}")

    @dp.message(Command("next"))
    async def next_handler(message: Message) -> None:
        model_id = registry.next_model()
        await message.answer(f"Переключено на: {model_id}")

    @dp.message(Command("refresh"))
    async def refresh_handler(message: Message) -> None:
        await message.answer("Обновляю список моделей...")
        await registry.refresh()
        await message.answer(f"Готово. Загружено моделей: {len(registry.models)}")

    @dp.message(Command("use"))
    async def use_handler(message: Message) -> None:
        parts = (message.text or "").split()
        if len(parts) != 2 or not parts[1].isdigit():
            await message.answer("Формат: /use <номер>")
            return

        idx = int(parts[1]) - 1
        if idx < 0 or idx >= len(registry.models):
            await message.answer("Неверный номер модели")
            return

        registry.current_idx = idx
        await message.answer(f"Выбрана модель: {registry.current_model()}")

    @dp.message(F.text)
    async def text_handler(message: Message) -> None:
        prompt = (message.text or "").strip()
        if not prompt:
            return

        model_id = registry.current_model()
        wait_msg = await message.answer(f"Думаю... (модель: {model_id})")

        try:
            result = await agent.answer(model_id=model_id, text=prompt)
            result = result.strip() or "Модель не вернула ответ."
            await wait_msg.edit_text(result[:4000])
        except Exception as exc:
            logger.exception("Model failed: %s", exc)
            alt = registry.next_model()
            await wait_msg.edit_text(
                "Ошибка у текущей модели. Переключил на следующую: "
                f"{alt}\nПовтори запрос."
            )

    logger.info("Bot is running")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
