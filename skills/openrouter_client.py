from pathlib import Path
import json
import requests
import time
import os

class OpenRouterFreeClient:
    def __init__(self, api_key=None, config_path=None):
        self.api_key = api_key or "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"
        self.base_url = "https://openrouter.ai/api/v1/chat/completions"
        self.config_path = config_path
        self.models = self._load_models()

    def _load_models(self):
        # Default prioritized list embedded in the script for self-containment
        default_models = [
            "google/gemma-3-27b-it:free",
            "meta-llama/llama-3.3-70b-instruct:free",
            "mistralai/mistral-small-3.1-24b-instruct:free",
            "qwen/qwen3-next-80b-a3b-instruct:free",
            "nvidia/nemotron-3-nano-30b-a3b:free",
            "deepseek/deepseek-r1-0528:free"
        ]

        if self.config_path and Path(self.config_path).exists():
            try:
                with open(self.config_path, 'r') as f:
                    config = json.load(f)
                    return config.get('preferred_order', []) + [m for m in config.get('free_models', []) if m not in config.get('preferred_order', [])]
            except Exception as e:
                print(f"⚠️ Error loading config: {e}. Using defaults.")
        
        return default_models

    def chat_completion(self, messages, max_retries=3):
        """
        Attempts to get a chat completion using free models.
        Iterates through the list of models until one works.
        """
        
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "HTTP-Referer": "http://localhost:8000",
            "Content-Type": "application/json"
        }

        for model in self.models:
            print(f"🔄 Trying model: {model}...")
            data = {
                "model": model,
                "messages": messages
            }

            try:
                response = requests.post(self.base_url, headers=headers, json=data, timeout=60)
                
                if response.status_code == 200:
                    result = response.json()
                    if 'choices' in result:
                        print(f"✅ Success with {model}!")
                        result['model'] = model # Add model name to result
                        return result
                    else:
                        print(f"⚠️ {model} returned invalid JSON structure: {result}")
                elif response.status_code == 429:
                    print(f"⏳ {model} is rate-limited (429). Skipping...")
                elif response.status_code == 502:
                    print(f"🔌 {model} network error (502). Skipping...")
                else:
                    print(f"❌ {model} failed with status {response.status_code}. Error: {response.text}")

            except Exception as e:
                print(f"❌ Exception with {model}: {e}")
            
            # Short pause before trying next model
            time.sleep(1)

        raise Exception("All free models failed.")

if __name__ == "__main__":
    client = OpenRouterFreeClient()
    msg = [{"role": "user", "content": "Tell me a very short joke about testing."}]
    try:
        response = client.chat_completion(msg)
        print("\nFinal Response:")
        print(response['choices'][0]['message']['content'])
    except Exception as e:
        print(f"\n❌ Failed: {e}")
