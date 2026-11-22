# The assistant's language model: setup

The assistant first searches your official documents (this needs no account). A **language model** then writes a
short answer from the passages it found. Without a model the assistant still works: it shows the matching
passages and says the answer writer is not available.

The backend works with any service that offers the common "chat completions" format. Three are built in:

| Provider | Cost | Good for | Watch out for |
|---|---|---|---|
| `groq` (default) | Free tier, no card at sign-up | Fast answers, the easiest start | Groq retired its older Llama models for free keys on 16 August 2026, so older tutorials name models that no longer work. Limits and model names keep changing |
| `gemini` | Free tier, no card | Google's models | On the free tier, Google says prompts may be used to improve its products. Model names change |
| `ollama` | Free, runs on your own computer | Works offline, nothing leaves your laptop | Slow on 8 GB of RAM; you must install it and download a model |

**Privacy rule for every provider:** the question you type and up to 3 short passages from public documents are
sent to the provider. Never type a PAN, Aadhaar, salary, bank or other personal detail into the assistant.

## Option A: Groq (recommended)

1. Go to console.groq.com and sign up.
2. Open **API Keys**, click **Create API Key**, give it a name such as `taxease`, and copy the key. It is shown
   only once.
3. Open `backend\.env` and set (the `.env` file is never uploaded to GitHub):
   ```
   LLM_PROVIDER=groq
   LLM_API_KEY=paste-the-key-here
   ```
   Leave `LLM_MODEL` empty to use the built-in default (`openai/gpt-oss-120b`). If you see "model not found", the
   next step tells you exactly which models your key can use.
4. In the `backend` folder run `.\venv\Scripts\python.exe -m pip install -r requirements.txt` (this installs the
   small `openai` library the backend now uses).
5. Test it without logging in or starting the app:
   ```
   .\venv\Scripts\python.exe check_llm.py
   ```
   You should see `IT WORKS. The model answered: ...`. If the model name is wrong, the script prints the list of
   models your key can use. Copy one into `LLM_MODEL=` in `backend\.env`, save, and run it again.
6. Stop the backend (Ctrl+C), start it again, sign in, and ask the assistant a question.

## Option B: Google Gemini

1. Go to aistudio.google.com/apikey and create an API key.
2. In `backend\.env`:
   ```
   LLM_PROVIDER=gemini
   LLM_API_KEY=paste-the-key-here
   LLM_MODEL=paste-a-current-model-name-from-AI-Studio
   ```
   Gemini has no built-in default because its model names change quickly.
3. Run `check_llm.py` (step 5 above). Some Gemini models "think" before answering and can use up the answer
   space; if the answer comes back empty, pick a lighter "flash" or "flash-lite" model.

## Option C: Ollama (on your laptop, no internet needed)

1. Install Ollama from ollama.com and let it start.
2. Download a small model (check ollama.com/library for current names): `ollama pull qwen2.5:3b`
3. In `backend\.env`:
   ```
   LLM_PROVIDER=ollama
   LLM_TIMEOUT_SECONDS=120
   ```
4. Run `check_llm.py`. On 8 GB of RAM close other big programs first; the first answer can take a minute.

## Keep your key safe

- `.env` is ignored by Git. Check with `git status`: `backend/.env` must **not** appear in the list.
- If a key was ever uploaded, shown in a chat or committed, delete it in the provider's console and create a new
  one. Deleting the file is not enough.
- Never paste your key into a chat, a screenshot or an issue.

## If `check_llm.py` says it did not work

| Code shown | Meaning | Fix |
|---|---|---|
| `LLM_API_KEY is empty` | The key is missing | Add it to `backend\.env` and save |
| `AuthenticationError (HTTP 401)` | The key was rejected | Create a new key and paste it again, with no spaces or quotes |
| `NotFoundError (HTTP 404)` | Wrong or retired model name | `check_llm.py` prints the models your key can use. Put one in `LLM_MODEL` |
| `EmptyAnswer` | The model used its whole answer space thinking | Pick a non-"reasoning" model, or set `LLM_REASONING_EFFORT=low` |
| `RateLimitError (HTTP 429)` | A free limit was reached | Wait a minute, or check your quota in the console |
| `APIConnectionError` | Cannot reach the provider | Check your internet; for Ollama check that it is running |
| `APITimeoutError` | Too slow | Try again, pick a smaller model, or raise `LLM_TIMEOUT_SECONDS` |

The app has its own limit as well: 20 assistant questions per 10 minutes per signed-in person.

## Settings reference

| Variable | Meaning |
|---|---|
| `LLM_PROVIDER` | `groq`, `gemini`, `ollama`, or any name if you also set `LLM_BASE_URL` |
| `LLM_API_KEY` | Key from the provider (not needed for `ollama`) |
| `LLM_MODEL` | Model name. Defaults: groq `openai/gpt-oss-120b`, ollama `qwen2.5:3b`. Required for gemini |
| `LLM_REASONING_EFFORT` | Only for "reasoning" models: `low`, `medium`, `high` (some models use `none`). The default sends `low` to `gpt-oss` models and nothing to others |
| `LLM_BASE_URL` | Only for a provider that is not built in |
| `LLM_TIMEOUT_SECONDS` | How long to wait before giving up (default 25) |

## What was tested

The request format, key handling, retries, timeouts, wrong-key, wrong-model, rate-limit and unreachable-server
cases, the "reasoning" setting and the model list were tested with the real client library against a fake provider
(22 tests). It was **not** tested against
real Groq, Gemini or Ollama, because no keys were available. Use `check_llm.py` to confirm your own setup.
