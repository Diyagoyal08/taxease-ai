"""The assistant's language-model settings, tested against a real OpenAI-style client and a fake provider."""
import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

import answerer

BACKEND = Path(__file__).parent
PASSAGES = [{"text": "ITR-1 is for resident individuals with total income up to 50 lakh.", "source": "itr1.pdf", "page": 2, "score": 0.5}]
LLM_VARS = ["LLM_PROVIDER", "LLM_API_KEY", "LLM_MODEL", "LLM_BASE_URL", "LLM_TIMEOUT_SECONDS", "LLM_REASONING_EFFORT"]


def reply(text):
    return {"id": "x", "object": "chat.completion", "created": 0, "model": "m",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": "stop"}]}


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    for name in LLM_VARS:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def provider():
    """A small fake AI service. Add (status, body, delay) tuples to state["script"] to control its answers."""
    state = {"requests": [], "script": []}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            models = ["openai/gpt-oss-120b", "whisper-large-v3", "qwen/qwen3.6-27b", "playai-tts"]
            data = json.dumps({"object": "list", "data": [{"id": name, "object": "model"} for name in models]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            state["requests"].append({"path": self.path, "auth": self.headers.get("Authorization"), "body": body})
            status, payload, delay = state["script"].pop(0) if state["script"] else (200, reply("The limit is 50 lakh [1]."), 0)
            time.sleep(delay)
            data = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    state["url"] = f"http://127.0.0.1:{server.server_port}/v1"
    yield state
    server.shutdown()


def configure(monkeypatch, url, **extra):
    settings = {"LLM_PROVIDER": "custom", "LLM_BASE_URL": url, "LLM_API_KEY": "test-key-123", "LLM_MODEL": "test-model", **extra}
    for name, value in settings.items():
        monkeypatch.setenv(name, value)


# ---- choosing a provider ----

def test_groq_is_the_default_and_needs_a_key():
    settings = answerer.llm_settings()
    assert settings["provider"] == "groq"
    assert settings["base_url"] == "https://api.groq.com/openai/v1"
    assert settings["model"]
    assert answerer.missing_setting(settings) == "LLM_API_KEY"


def test_gemini_needs_a_model_name(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("LLM_API_KEY", "k")
    assert answerer.llm_settings()["base_url"] == "https://generativelanguage.googleapis.com/v1beta/openai/"
    assert answerer.missing_setting(answerer.llm_settings()) == "LLM_MODEL"
    monkeypatch.setenv("LLM_MODEL", "some-model")
    assert answerer.missing_setting(answerer.llm_settings()) is None


def test_ollama_runs_without_a_key(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    settings = answerer.llm_settings()
    assert settings["base_url"] == "http://localhost:11434/v1"
    assert answerer.missing_setting(settings) is None


def test_unknown_provider_needs_an_address(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "myhost")
    monkeypatch.setenv("LLM_API_KEY", "k")
    monkeypatch.setenv("LLM_MODEL", "m")
    assert answerer.missing_setting(answerer.llm_settings()) == "LLM_BASE_URL"
    monkeypatch.setenv("LLM_BASE_URL", "https://example.com/v1")
    assert answerer.missing_setting(answerer.llm_settings()) is None


def test_your_own_settings_beat_the_presets(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setenv("LLM_MODEL", "my-model")
    monkeypatch.setenv("LLM_BASE_URL", "https://proxy.example.com/v1")
    settings = answerer.llm_settings()
    assert settings["model"] == "my-model" and settings["base_url"] == "https://proxy.example.com/v1"


def test_nothing_configured_gives_a_clear_message_and_makes_no_request():
    result = answerer.generate_answer("question?", PASSAGES)
    assert result["answered"] is False and result["error"] == "LLM_API_KEY missing"
    assert result["sources"][0]["source"] == "itr1.pdf"


# ---- the real client against a fake provider ----

def test_a_good_answer_sends_the_right_request(monkeypatch, provider):
    configure(monkeypatch, provider["url"])
    result = answerer.generate_answer("What is the limit?", PASSAGES)
    assert result["answered"] is True and "50 lakh" in result["answer"]
    request = provider["requests"][0]
    assert request["path"] == "/v1/chat/completions"
    assert request["auth"] == "Bearer test-key-123"
    assert request["body"]["model"] == "test-model" and request["body"]["temperature"] == 0
    roles = [message["role"] for message in request["body"]["messages"]]
    assert roles == ["system", "user"]
    assert "itr1.pdf" in request["body"]["messages"][1]["content"] and "What is the limit?" in request["body"]["messages"][1]["content"]


def test_not_found_from_the_model_is_reported(monkeypatch, provider):
    configure(monkeypatch, provider["url"])
    provider["script"].append((200, reply("NOT_FOUND"), 0))
    result = answerer.generate_answer("Due date?", PASSAGES)
    assert result["answered"] is False and result["sources"] == [] and result["error"] is None


def test_usage_limit_gets_a_friendly_message_and_one_retry(monkeypatch, provider):
    configure(monkeypatch, provider["url"])
    provider["script"] += [(429, {"error": {"message": "slow down"}}, 0)] * 2
    result = answerer.generate_answer("question?", PASSAGES)
    assert "usage limit" in result["answer"] and result["error"] == "RateLimitError (HTTP 429)"
    assert len(provider["requests"]) == 2


def test_a_rejected_key_is_not_retried_and_never_shown(monkeypatch, provider):
    configure(monkeypatch, provider["url"])
    provider["script"].append((401, {"error": {"message": "bad key test-key-123"}}, 0))
    result = answerer.generate_answer("question?", PASSAGES)
    assert result["error"] == "AuthenticationError (HTTP 401)"
    assert "test-key-123" not in json.dumps(result)
    assert len(provider["requests"]) == 1


def test_a_wrong_model_name_is_reported(monkeypatch, provider):
    configure(monkeypatch, provider["url"])
    provider["script"].append((404, {"error": {"message": "model not found"}}, 0))
    assert answerer.generate_answer("question?", PASSAGES)["error"] == "NotFoundError (HTTP 404)"


def test_a_slow_provider_times_out(monkeypatch, provider):
    configure(monkeypatch, provider["url"], LLM_TIMEOUT_SECONDS="0.3")
    provider["script"] += [(200, reply("late"), 1.2)] * 2
    result = answerer.generate_answer("question?", PASSAGES)
    assert result["answered"] is False and result["error"] == "APITimeoutError"


def test_an_unreachable_provider_is_reported(monkeypatch):
    configure(monkeypatch, "http://127.0.0.1:9/v1")
    assert answerer.generate_answer("question?", PASSAGES)["error"] == "APIConnectionError"


# ---- the check_llm.py helper ----

def run_checker(env, **extra_environment):
    """Run check_llm.py in a clean child process.

    Every LLM_ setting is set to empty first, so a real backend/.env on your computer cannot leak in
    (python-dotenv never overrides a variable that already exists, even an empty one).
    """
    base = {key: value for key, value in os.environ.items() if not key.startswith("LLM_")}
    clean = {name: "" for name in LLM_VARS}
    return subprocess.run([sys.executable, "check_llm.py"], cwd=BACKEND, env={**base, **clean, **env, **extra_environment},
                          capture_output=True, text=True, encoding="utf-8", timeout=60)


def test_checker_says_it_works_and_hides_the_key(provider):
    done = run_checker({"LLM_PROVIDER": "custom", "LLM_BASE_URL": provider["url"], "LLM_API_KEY": "secret-key-999", "LLM_MODEL": "m"})
    assert done.returncode == 0 and "IT WORKS" in done.stdout
    assert "secret-key-999" not in done.stdout + done.stderr


def test_checker_explains_a_rejected_key(provider):
    provider["script"].append((401, {"error": {"message": "nope"}}, 0))
    done = run_checker({"LLM_PROVIDER": "custom", "LLM_BASE_URL": provider["url"], "LLM_API_KEY": "wrong", "LLM_MODEL": "m"})
    assert done.returncode == 1 and "key was rejected" in done.stdout


def test_checker_says_what_is_missing():
    done = run_checker({"LLM_PROVIDER": "groq"})
    assert done.returncode == 1 and "LLM_API_KEY is empty" in done.stdout


# ---- current Groq models and "reasoning" models ----

def test_the_groq_default_is_a_current_model():
    assert answerer.llm_settings()["model"] == "openai/gpt-oss-120b"


def test_reasoning_models_get_a_short_thinking_budget(monkeypatch, provider):
    configure(monkeypatch, provider["url"], LLM_MODEL="openai/gpt-oss-120b")
    answerer.generate_answer("question?", PASSAGES)
    assert provider["requests"][0]["body"]["reasoning_effort"] == "low"


def test_other_models_are_sent_no_reasoning_setting(monkeypatch, provider):
    configure(monkeypatch, provider["url"], LLM_MODEL="some-other-model")
    answerer.generate_answer("question?", PASSAGES)
    assert "reasoning_effort" not in provider["requests"][0]["body"]


def test_you_can_set_the_reasoning_effort_yourself(monkeypatch, provider):
    configure(monkeypatch, provider["url"], LLM_MODEL="qwen/qwen3.6-27b", LLM_REASONING_EFFORT="none")
    answerer.generate_answer("question?", PASSAGES)
    assert provider["requests"][0]["body"]["reasoning_effort"] == "none"


def test_an_empty_answer_is_not_mistaken_for_a_refusal(monkeypatch, provider):
    configure(monkeypatch, provider["url"])
    provider["script"].append((200, reply(""), 0))
    result = answerer.generate_answer("question?", PASSAGES)
    assert result["answered"] is False and result["error"] == "EmptyAnswer"
    assert result["sources"][0]["source"] == "itr1.pdf"


def test_checker_lists_usable_models_when_the_name_is_wrong(provider):
    provider["script"].append((404, {"error": {"message": "model does not exist"}}, 0))
    done = run_checker({"LLM_PROVIDER": "custom", "LLM_BASE_URL": provider["url"], "LLM_API_KEY": "k", "LLM_MODEL": "old-model"})
    assert done.returncode == 1
    assert "openai/gpt-oss-120b" in done.stdout and "qwen/qwen3.6-27b" in done.stdout
    assert "whisper" not in done.stdout and "tts" not in done.stdout
    assert "LLM_MODEL=" in done.stdout


# ---- empty or mistyped settings, and the Windows console ----

def test_empty_settings_fall_back_to_the_defaults(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "")
    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", "")
    settings = answerer.llm_settings()
    assert settings["provider"] == "groq" and settings["timeout"] == 25.0


@pytest.mark.parametrize("text", ["abc", "0", "-5"])
def test_a_mistyped_timeout_does_not_crash(monkeypatch, text):
    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", text)
    assert answerer.llm_settings()["timeout"] == 25.0


def test_the_checker_survives_a_console_that_cannot_print_the_rupee_sign(provider):
    provider["script"].append((200, reply("The limit is \u20b950 lakh."), 0))
    done = run_checker(
        {"LLM_PROVIDER": "custom", "LLM_BASE_URL": provider["url"], "LLM_API_KEY": "k", "LLM_MODEL": "m"},
        PYTHONIOENCODING="cp1252",
    )
    assert done.returncode == 0 and "IT WORKS" in done.stdout
