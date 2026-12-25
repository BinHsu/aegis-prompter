"""Optional offline subtitle engines. No model or package imports during preflight."""
import json
import select
import subprocess


class Apple:
    supports_mixed = True

    def __init__(self, path):
        self.process = subprocess.Popen([str(path)], stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                        text=True, encoding="utf8")
        try:
            if self.read().get("status") != "ready":
                raise RuntimeError("Apple languages unavailable")
        except Exception:
            self.close()
            raise

    def read(self):
        if not select.select([self.process.stdout], [], [], 8)[0]:
            raise TimeoutError("Apple helper timed out")
        response = json.loads(self.process.stdout.readline())
        if "error" in response:
            raise RuntimeError("Apple translation unavailable")
        return response

    def translate(self, text, target, glossary):
        if glossary:
            raise ValueError("Apple Translation has no glossary")
        if target not in ("en", "zh-CN", "zh-TW"):
            raise ValueError("Invalid target")
        self.process.stdin.write(json.dumps(dict(text=text, target=target)) + "\n")
        self.process.stdin.flush()
        try:
            return self.read()["text"]
        except Exception:
            # A late result must never be interpreted as the next turn's translation.
            self.close()
            raise

    def close(self):
        self.process.stdin.close()
        self.process.stdout.close()
        self.process.wait(timeout=5)


def prompt(row):
    terms = [f"{src} translates to {dst}" for src, dst in row["glossary"]]
    prefix = "Reference the following translations:\n" + "\n".join(terms) + "\n\n" if terms else ""
    lang = {"zh-TW": "Traditional Chinese (Taiwan, zh-Hant, traditional characters only)",
            "zh-CN": "Simplified Chinese (zh-CN, simplified characters only)",
            "en": "English"}[row["target"]]
    return (prefix + f"Translate every word of the following multilingual text into {lang}. "
            "Only output the translation without explanation:\n\n" + row["text"])


class GGUF:
    supports_mixed = True

    def __init__(self, path):
        from llama_cpp import Llama, llama_supports_gpu_offload
        if llama_supports_gpu_offload():
            raise RuntimeError("A CPU-only llama.cpp build is required")
        self.model = Llama(model_path=str(path), n_gpu_layers=0, n_threads=4, n_ctx=1024,
                           verbose=False, seed=7)

    def translate(self, text, target, glossary):
        terms = [(pair["source"], pair["target"]) for pair in glossary]
        instruction = prompt(dict(text=text, target=target, glossary=terms))
        result = self.model.create_chat_completion(
            messages=[{"role": "user", "content": instruction}], temperature=0, max_tokens=96)
        return result["choices"][0]["message"]["content"] or ""

    def close(self):
        self.model.close()
