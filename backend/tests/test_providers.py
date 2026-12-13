import base64
import json

import httpx
import pytest

from voxam.config import Settings
from voxam.providers import Award, Providers, RateLimited


def test_provider_payloads_and_rate_limits():
    settings = Settings(GROQ_API_KEY="test-groq", GROQ_MODEL="test-model", SARVAM_API_KEY="test-sarvam")
    provider = Providers(settings)
    calls = []

    def reply(request):
        calls.append(request)
        if request.url.host == "api.groq.com":
            body = json.loads(request.content)
            assert request.url.path == "/openai/v1/chat/completions"
            assert request.headers["Authorization"] == "Bearer test-groq"
            assert body["model"] == "test-model" and body["response_format"] == {"type": "json_object"}
            evidence = json.loads(body["messages"][1]["content"])
            if evidence.get("history") == "limit":
                return httpx.Response(429, headers={"Retry-After": "2.5"})
            answer = {"points": 3, "justification": "Evidence", "uncertain": True} if "max_points" in evidence else {"question": "Question?"}
            return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(answer)}}]})
        assert request.url.host == "api.sarvam.ai" and request.headers["api-subscription-key"] == "test-sarvam"
        if request.url.path == "/speech-to-text":
            for value in (b"saaras:v4", b"unknown", b"codemix", b"answer.wav", b"WAV data"):
                assert value in request.content
            return httpx.Response(200, json={"transcript": "  Speech  "})
        assert request.url.path == "/text-to-speech"
        assert json.loads(request.content) == {"text": "Question?", "language_code": "en-IN", "model": "bulbul:v3"}
        return httpx.Response(200, json={"audios": [base64.b64encode(b"speech").decode()]})

    provider.http.close()
    with httpx.Client(transport=httpx.MockTransport(reply)) as replacement:
        provider.http = replacement
        assert provider.question("source", "criterion", "", 3, "en-IN") == "Question?"
        assert provider.translate("Question?", "hi-IN") == "Question?"
        assert provider.grade("criterion", 5, "Question?", "Speech", "source") == Award(3, "Evidence", True)
        assert provider.transcribe(b"WAV data") == "Speech"
        assert provider.synthesize("Question?", "en-IN") == b"speech"
        with pytest.raises(RateLimited) as caught:
            provider.question("source", "criterion", "limit", 3, "en-IN")
        assert caught.value.retry_after_ms == 2500
    assert len(calls) == 6
