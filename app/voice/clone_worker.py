"""Процесс с моделью XTTS-v2. Запускается из окружения клона, а не приложения.

Читает из стандартного ввода строки {"text": ..., "speed": ...} и отвечает
строками {"rate": ..., "audio": base64 с 16-битным звуком} или {"error": ...}.
Когда приложение закрывается, ввод заканчивается и процесс завершается.
"""

import base64
import json
import sys
from pathlib import Path

RATE = 24000


def load(folder: Path):
    """Загружает модель и один раз запоминает особенности голоса из образцов."""
    import torch
    from TTS.tts.configs.xtts_config import XttsConfig
    from TTS.tts.models.xtts import Xtts

    config = XttsConfig()
    config.load_json(str(folder / "model" / "config.json"))
    model = Xtts.init_from_config(config)
    model.load_checkpoint(config, checkpoint_dir=str(folder / "model"), eval=True)
    if torch.cuda.is_available():
        model.cuda()
    samples = sorted(str(path) for path in (folder / "reference").glob("*.wav"))
    latent, embedding = model.get_conditioning_latents(
        audio_path=samples, gpt_cond_len=30, gpt_cond_chunk_len=6, max_ref_length=30,
    )

    def speak(text: str, speed: float) -> bytes:
        # Без конечной точки модель иногда добавляет в конце лишние звуки.
        sound = model.inference(
            text.rstrip(" .") if text.rstrip().endswith(".") else text,
            "ru", latent, embedding, speed=speed, temperature=0.65,
        )["wav"]
        samples = torch.as_tensor(sound).clamp(-1, 1) * 32767
        return samples.to(torch.int16).cpu().numpy().tobytes()

    return speak


def main() -> int:
    """Загружает клон голоса и отвечает на запросы программы, пока она их присылает."""
    # Библиотеки печатают свои сообщения. Чтобы они не смешались с ответами,
    # обычный вывод уходит в журнал, а ответы — в сохранённый поток.
    answers, sys.stdout = sys.stdout, sys.stderr
    sys.stdin.reconfigure(encoding="utf-8")

    def reply(message: dict) -> None:
        print(json.dumps(message), file=answers, flush=True)

    speak = load(Path(sys.argv[1]))
    reply({"ready": True})
    for line in sys.stdin:
        try:
            request = json.loads(line)
            audio = speak(request["text"], float(request["speed"]))
            reply({"rate": RATE, "audio": base64.b64encode(audio).decode()})
        except Exception as error:
            print(repr(error), file=sys.stderr, flush=True)
            reply({"error": type(error).__name__})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
