import base64
import json
import logging
import math
import re
import time
from dataclasses import dataclass

import httpx

from . import prompts
from .api import java_length, java_strip

log = logging.getLogger(__name__)


class ProviderFailure(Exception):
    pass


class RateLimited(ProviderFailure):
    def __init__(self, retry_after_ms):
        self.retry_after_ms = retry_after_ms


@dataclass(frozen=True)
class Award:
    points: int
    justification: str
    uncertain: bool


def retry_after_ms(header):
    try:
        seconds = float(header)
        if math.isfinite(seconds) and seconds >= 0:
            return math.ceil(min(86400, max(1, seconds)) * 1000)
    except (ValueError, TypeError):
        pass
    return 15000


def required_string(value, limit):
    if not isinstance(value, str) or not java_strip(value) or java_length(value) > limit:
        raise ProviderFailure
    return value


class Providers:
    def __init__(self, settings):
        self.settings = settings
        self.http = httpx.Client(timeout=httpx.Timeout(25, connect=8))

    def question(self, context, criterion, history, difficulty, language):
        if self.settings.fake_providers:
            if java_strip(history):
                return "Building on your previous answer, how would you test that your approach behaves correctly when an input fails?"
            return "Can you explain the purpose of your project or topic and describe one key design decision?"
        result = self.groq(prompts.QUESTION, dict(context=context, criterion=criterion, history=history,
                                                  difficulty=difficulty, question_language=language))
        return required_string(result.get("question"), 1000)

    def translate(self, question, language):
        if self.settings.fake_providers:
            return question
        return required_string(self.groq(prompts.TRANSLATE, dict(question=question, target_language=language)).get("question"), 1000)

    def grade(self, criterion, max_points, question, transcript, context):
        if self.settings.fake_providers:
            points = max_points if len(re.split(r"\s+", java_strip(transcript), flags=re.ASCII)) >= 8 else max_points // 3
            return Award(points, "Offline test score based on the sample answer length.", False)
        result = self.groq(prompts.GRADE, dict(criterion=criterion, max_points=max_points, question=question,
                                              transcript=transcript, context=context))
        points, uncertain = result.get("points"), result.get("uncertain")
        if type(points) is not int or not 0 <= points <= max_points or type(uncertain) is not bool:
            raise ProviderFailure
        return Award(points, required_string(result.get("justification"), 1200), uncertain)

    def groq(self, system, data):
        settings = self.settings
        if not java_strip(settings.groq_api_key) or not java_strip(settings.groq_model):
            raise ProviderFailure
        started = time.monotonic()
        try:
            response = self.http.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {settings.groq_api_key}"},
                json={"model": settings.groq_model, "temperature": 0.2, "max_completion_tokens": 1000,
                      "response_format": {"type": "json_object"}, "messages": [
                          {"role": "system", "content": system},
                          {"role": "user", "content": json.dumps(data, ensure_ascii=False, separators=(",", ":"))},
                      ]},
            )
            if response.status_code == 429:
                raise RateLimited(retry_after_ms(response.headers.get("Retry-After")))
            response.raise_for_status()
            payload = response.json()
            usage = payload.get("usage", {})
            log.info("provider=groq ms=%d input_tokens=%s output_tokens=%s", self.elapsed(started),
                     usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0))
            result = json.loads(payload["choices"][0]["message"]["content"])
            if not isinstance(result, dict):
                raise ProviderFailure
            return result
        except RateLimited:
            raise
        except Exception as error:
            self.failure("groq", "chat", started, error)
            raise ProviderFailure from error

    def transcribe(self, wav):
        if self.settings.fake_providers:
            return "The design validates input before saving the result."
        started = time.monotonic()
        try:
            response = self.sarvam("speech-to-text", data={
                "model": self.settings.sarvam_stt_model, "language_code": "unknown", "mode": "codemix",
            }, files={"file": ("answer.wav", wav, "application/octet-stream")})
            transcript = response.get("transcript")
            if not isinstance(transcript, str):
                raise ProviderFailure
            log.info("provider=sarvam stage=stt ms=%d audio_bytes=%d", self.elapsed(started), len(wav))
            return java_strip(transcript)
        except Exception as error:
            self.failure("sarvam", "stt", started, error)
            raise ProviderFailure from error

    def synthesize(self, question, language):
        if self.settings.fake_providers:
            return b""
        started = time.monotonic()
        try:
            result = self.sarvam("text-to-speech", json={
                "text": question, "language_code": language, "model": self.settings.sarvam_tts_model,
            })
            value = required_string(result["audios"][0], 8000000)
            audio = base64.b64decode(value + "=" * (-len(value) % 4), validate=True)
            log.info("provider=sarvam stage=tts ms=%d characters=%d", self.elapsed(started), java_length(question))
            return audio
        except Exception as error:
            self.failure("sarvam", "tts", started, error)
            raise ProviderFailure from error

    def sarvam(self, path, **kwargs):
        if not java_strip(self.settings.sarvam_api_key):
            raise ProviderFailure
        response = self.http.post(f"https://api.sarvam.ai/{path}",
                                  headers={"api-subscription-key": self.settings.sarvam_api_key}, **kwargs)
        response.raise_for_status()
        return response.json()

    @staticmethod
    def elapsed(started):
        return int((time.monotonic() - started) * 1000)

    def failure(self, provider, stage, started, error):
        status = error.response.status_code if isinstance(error, httpx.HTTPStatusError) else type(error).__name__
        log.warning("provider=%s stage=%s elapsed_ms=%d status=%s", provider, stage, self.elapsed(started), status)
