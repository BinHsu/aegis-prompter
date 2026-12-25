"""Optional offline subtitle engines. No model or package imports during preflight."""
from contextlib import suppress
import json
import select
import subprocess
import time


class Apple:
    supports_mixed = True

    def __init__(self, path, target):
        self.process = subprocess.Popen([str(path), target], stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        try:
            if self.read().get("status") != "ready":
                raise RuntimeError(f"Apple languages unavailable for {target}")
        except Exception:
            self.close()
            raise

    def read(self):
        # A partial line must not turn the readiness timeout into a blocking readline.
        deadline = time.monotonic() + 8
        data = bytearray()
        while not data.endswith(b"\n"):
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not select.select([self.process.stdout], [], [], remaining)[0]:
                raise TimeoutError("Apple helper timed out")
            chunk = self.process.stdout.read1(65536)
            if not chunk:
                raise EOFError("Apple helper closed output")
            data.extend(chunk)
        response = json.loads(data)
        if not isinstance(response, dict):
            raise ValueError("Invalid Apple helper response")
        return response

    def translate(self, text, target, glossary):
        if glossary:
            raise ValueError("Apple Translation has no glossary")
        if target not in ("en", "zh-CN", "zh-TW"):
            raise ValueError("Invalid target")
        if self.process is None:
            raise RuntimeError("Apple helper closed")
        request = json.dumps(dict(text=text, target=target)) + "\n"
        try:
            self.process.stdin.write(request.encode())
            self.process.stdin.flush()
            response = self.read()
            if not isinstance(response.get("error"), str):
                if not isinstance(response.get("text"), str):
                    raise ValueError("Invalid Apple helper response")
                return response["text"]
        except (OSError, EOFError, ValueError):
            # Never interpret a late or malformed result as the next translation.
            self.close()
            raise
        raise RuntimeError("Apple translation unavailable")

    def close(self):
        process, self.process = self.process, None
        if process is None:
            return
        for pipe in (process.stdin, process.stdout):
            with suppress(OSError):
                pipe.close()
        for stop in (None, process.terminate, process.kill):
            if stop:
                with suppress(OSError):
                    stop()
            with suppress(subprocess.TimeoutExpired, OSError):
                process.wait(timeout=1)
                return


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
        choice = result["choices"][0]
        if choice.get("finish_reason") == "length":
            raise RuntimeError("Translation truncated at the token limit")
        return choice["message"]["content"] or ""

    def close(self):
        self.model.close()
