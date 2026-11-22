"""Checks that the language-model settings in backend/.env work, without logging in or starting the app.

Run from the backend folder:   .\\venv\\Scripts\\python.exe check_llm.py
"""
import sys

# The Windows console often cannot print characters such as the rupee sign. Never crash on them.
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from answerer import generate_answer, list_models, llm_settings, missing_setting

HINTS = {
    "AuthenticationError": "The key was rejected. Create a new key in the provider's console and paste it again.",
    "PermissionDeniedError": "The key is not allowed to use this model or address. Check the provider's console.",
    "NotFoundError": "The model name or address is wrong. Copy a current model name from the provider's console.",
    "RateLimitError": "A limit was reached. Wait a minute and run this again, or check your quota in the console.",
    "APIConnectionError": "Could not reach the provider. Check your internet connection and LLM_BASE_URL (for Ollama: is it running?).",
    "APITimeoutError": "The provider took too long. Try again, or choose a smaller or faster model.",
}

settings = llm_settings()
print(f"Provider: {settings['provider']}")
print(f"Address:  {settings['base_url']}")
print(f"Model:    {settings['model']}")
print(f"Key:      {'set' if settings['api_key'] else 'MISSING'}")  # the key itself is never printed

missing = missing_setting(settings)
if missing:
    print(f"\nNot ready: {missing} is empty. Add it to backend/.env and run this again.")
    sys.exit(1)

sample = [{"text": "ITR-1 can be filed by a resident individual whose total income does not exceed 50 lakh rupees.",
           "source": "test", "page": 1}]
result = generate_answer("What is the income limit for ITR-1?", sample)

if result["answered"]:
    print(f"\nIT WORKS. The model answered: {result['answer']}")
    sys.exit(0)

print(f"\nIt did not work. Code: {result['error'] or 'the model replied NOT_FOUND'}")
for name, hint in HINTS.items():
    if result["error"] and name in result["error"]:
        print(f"Hint: {hint}")

if result["error"] and ("NotFoundError" in result["error"] or "PermissionDenied" in result["error"]):
    models = list_models(settings)
    if models:
        print("\nModels your key can use right now:")
        for name in models[:25]:
            print(f"  {name}")
        print("\nPick one, put it in backend/.env as  LLM_MODEL=<name>  and run this again.")
    else:
        print("\nCould not list the models. Open the provider's console and copy a current model name.")
sys.exit(1)
