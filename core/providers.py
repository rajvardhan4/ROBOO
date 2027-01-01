"""
Any-AI provider layer.

Three wire protocols cover every provider people actually use:

  anthropic  - Claude, through the official `anthropic` SDK
  gemini     - Google Gemini, native generateContent REST
  openai     - the OpenAI chat-completions shape, which OpenAI, Groq, NVIDIA,
               OpenRouter, DeepSeek, Mistral, xAI, Together, Ollama and
               LM Studio all speak

Each Session keeps its own native-format history and runs the tool loop:
send -> run the tools the model asked for -> send the results -> repeat until
the model answers in plain text.
"""
from __future__ import annotations

import copy
import functools
import itertools
import json
import queue
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

import requests

PRESETS: dict[str, dict] = {
    "anthropic":  {"label": "Anthropic Claude", "kind": "anthropic",
                   "base": "https://api.anthropic.com", "model": "claude-opus-5-5"},
    "gemini":     {"label": "Google Gemini", "kind": "gemini",
                   "base": "https://generativelanguage.googleapis.com/v1beta",
                   "model": "auto"},           # auto = the speed mode picks the model
    "openai":     {"label": "OpenAI", "kind": "openai",
                   "base": "https://api.openai.com/v1", "model": "gpt-4o-mini"},
    "groq":       {"label": "Groq", "kind": "openai",
                   "base": "https://api.groq.com/openai/v1", "model": "llama-3.3-70b-versatile"},
    "openrouter": {"label": "OpenRouter", "kind": "openai",
                   "base": "https://openrouter.ai/api/v1", "model": "openrouter/auto"},
    "deepseek":   {"label": "DeepSeek", "kind": "openai",
                   "base": "https://api.deepseek.com/v1", "model": "deepseek-chat"},
    "mistral":    {"label": "Mistral", "kind": "openai",
                   "base": "https://api.mistral.ai/v1", "model": "mistral-large-latest"},
    "xai":        {"label": "xAI Grok", "kind": "openai",
                   "base": "https://api.x.ai/v1", "model": "grok-3-mini"},
    "together":   {"label": "Together AI", "kind": "openai",
                   "base": "https://api.together.xyz/v1",
                   "model": "meta-llama/Llama-3.3-70B-Instruct-Turbo"},
    "nvidia":     {"label": "NVIDIA", "kind": "openai",
                   "base": "https://integrate.api.nvidia.com/v1", "model": "auto"},      # auto = see choose()
    "ollama":     {"label": "Ollama (local)", "kind": "openai",
                   "base": "http://localhost:11434/v1", "model": "llama3.2"},
    "lmstudio":   {"label": "LM Studio (local)", "kind": "openai",
                   "base": "http://localhost:1234/v1", "model": "local-model"},
    "custom":     {"label": "Custom (OpenAI-compatible)", "kind": "openai",
                   "base": "", "model": ""},
}

# Claude models that take output_config.effort and the refusal fallback.
_CLAUDE_EFFORT = ("claude-opus-5", "claude-sonnet-5", "claude-fable-5",
                  "claude-opus-4-8", "claude-opus-4-7", "claude-opus-4-6",
                  "claude-sonnet-4-6", "claude-haiku-5")
_CLAUDE_FALLBACK = ("claude-opus-5-5", "claude-opus-5", "claude-fable-5-1",
                    "claude-sonnet-5-5")


class ProviderError(Exception):
    def __init__(self, msg: str, status: int = 0):
        super().__init__(msg)
        self.status = status
        self.daily = False           # the quota of the whole day is used up, not that of a minute

    @property
    def transient(self) -> bool:
        """Worth trying another model: overloaded, rate-limited, retired or down."""
        return self.status in (404, 408, 429, 500, 502, 503, 504, 529) or self.status == -1


def fallback_models(cfg: dict, available: list[str]) -> list[str]:
    """Other models from the same provider to try when the chosen one is down,
    fastest-first. Only 'same family' models, so the assistant keeps its skills."""
    kind = preset(cfg.get("provider", "")).get("kind")
    cur = cfg.get("model", "")
    skip = ("image", "tts", "audio", "live", "embed", "thinking", "vision", "omni",
            "guard", "whisper", "moderation", "realtime", "search", "transcribe")
    cands = [m for m in available if m != cur and not any(s in m.lower() for s in skip)]

    def ver(m: str) -> float:          # newest first; "-latest" aliases count as new
        if "latest" in m:
            return 99.0
        v = re.search(r"(\d+(?:\.\d+)?)", m)
        return float(v.group(1)) if v else 0.0

    if kind == "gemini":
        cands = [m for m in cands if "flash" in m or "pro" in m]
        rank = lambda m: (0 if "lite" in m else 1 if "flash" in m else 2, "preview" in m, -ver(m))
    elif kind == "anthropic":
        rank = lambda m: (0 if "sonnet" in m else 1 if "haiku" in m else 2, m)
    elif cfg.get("provider") == "nvidia":
        return [m for m in nvidia_models(available) if m != cur][:6]
    else:
        return []          # arbitrary OpenAI-compatible catalogues: don't guess
    return sorted(cands, key=rank)[:6]


# NVIDIA lists everything it hosts: also what only embeds, ranks, filters, draws, translates or judges.
_NO_CHAT = re.compile(r"embed|rerank|retriev|guard|safety|nemoguard|topic-control|clip|image|video|audio|diffusion|flux|"
                      r"detector|gliner|translat|riva|asr|tts|whisper|parakeet|canary|ocr|parse|reward|calibration|"
                      r"decision|decider|cosmos|starcoder|code-?gen|bge|arctic", re.I)


def nvidia_models(available: list[str]) -> list[str]:
    """Those one can talk to, the quickest kind first. Only the names are known: choose() really tries them."""
    def rank(m: str):
        n = m.lower()
        size = re.search(r"(\d+)b(?![a-z0-9])", n)
        active = re.search(r"-a(\d+)b", n)           # a mixture of experts is as fast as its active part
        big = int((active or size)[1]) if active or size else 0
        return (bool(re.search(r"reasoning|thinking|-pro\b|preview|ultra", n)), big > 40,
                not re.search(r"lightning|flash|turbo|nemotron", n), "gemma-3" in n, big, n)
    return sorted((m for m in available if not _NO_CHAT.search(m)), key=rank)


def detect_provider(key: str) -> str:
    """Best guess from the key's prefix. The user can always override it."""
    k = (key or "").strip()
    if k.startswith("sk-ant-"):
        return "anthropic"
    if k.startswith(("AIza", "AQ.")):
        return "gemini"
    if k.startswith("gsk_"):
        return "groq"
    if k.startswith("sk-or-"):
        return "openrouter"
    if k.startswith("nvapi-"):
        return "nvidia"
    if k.startswith("xai-"):
        return "xai"
    if k.startswith("sk-"):
        return "openai"
    return ""


def preset(provider: str) -> dict:
    return PRESETS.get(provider, PRESETS["custom"])


def _base(cfg: dict) -> str:
    return (cfg.get("base_url") or preset(cfg.get("provider", "")).get("base") or "").rstrip("/")


def _http_error(r: requests.Response) -> ProviderError:
    try:
        j = r.json()
        msg = (j.get("error") or {}).get("message") if isinstance(j.get("error"), dict) \
            else j.get("error") or j.get("message") or r.text
    except Exception:
        msg = r.text
    hint = {401: "API key galat hai ya expire ho gayi.",
            403: "Is key ko permission nahi hai.",
            404: "Model ya endpoint nahi mila.",
            429: "Quota / rate limit khatam - thodi der baad try karo."}.get(r.status_code, "")
    if r.status_code == 429 and "nvidia.com" in str(r.url):
        return ProviderError("NVIDIA ki limit abhi poori ho gayi hai. Ek minute ruk kar phir bolo.", 429)
    e = ProviderError(f"HTTP {r.status_code}: {str(msg)[:300]} {hint}".strip(), r.status_code)
    e.daily = r.status_code == 429 and "PerDay" in r.text
    return e


# Reusing the connection saves the TLS handshake on every step of a turn.
_http = requests.Session()


def _post_retry(url: str, headers: dict, body: dict) -> requests.Response:
    """POST a streaming request, once more after a dropped connection - Wi-Fi blips
    are common and a second try usually lands. A real outage still surfaces."""
    for attempt in (0, 1):
        try:
            return _http.post(url, headers=headers, json=body, timeout=(10, 60), stream=True)
        except requests.RequestException as e:
            if attempt:
                raise ProviderError(f"Network error: {e}", -1)
            time.sleep(0.5)


_pace: dict[str, tuple[float, float]] = {}       # model -> (seconds until it begins to answer, when measured)

_asked: dict[str, float] = {}                    # model -> since when an answer is awaited


def _measured(model: str, seconds: float) -> None:
    old = pace(model)
    _pace[model] = (seconds if old is None else .5 * old + .5 * seconds, time.time())


def pace(model: str) -> float | None:
    """How fast this model has been in the last minutes; None when that is not known."""
    s, at = _pace.get(model, (0.0, 0.0))
    return s if time.time() - at < 300 else None


def fastest_first(models: list[str]) -> list[str]:
    """The first model keeps its place unless another one is clearly faster at the moment."""
    def speed(m):
        waiting = time.time() - _asked[m] if m in _asked else 0      # still silent: at least that slow
        return max(pace(m) or 1.3, waiting) * (.75 if m == models[0] else 1)
    return sorted(models, key=speed)


def _first(tries: list[str], open_: Callable[[str], requests.Response], failed: Callable[[str, ProviderError], None],
           after: float = 1.5):
    """Ask the first model; when it is still silent after `after` seconds, or is overloaded, ask the
    next one as well. The one that starts to answer first wins: servers now and then sit on a
    single request for many seconds. Returns (model, response, its lines)."""
    out: queue.Queue = queue.Queue()
    over = threading.Event()

    def ask(model: str) -> None:
        t = _asked[model] = time.time()
        try:
            r = open_(model)
            lines = None
            if r.ok:
                lines = iter(r.iter_lines())
                lines = itertools.chain([next(lines, b"")], lines)      # it has begun to answer
                _measured(model, time.time() - t)
            if over.is_set():
                r.close()
            out.put((model, r, lines))
        except requests.RequestException as e:
            out.put((model, ProviderError(f"Network error: {e}", -1), None))
        except ProviderError as e:
            out.put((model, e, None))
        finally:
            if _asked.get(model) == t:
                del _asked[model]

    if len(tries) == 1:                          # nobody to race against
        ask(tries[0])
    waiting, problem = list(tries[1:]), None
    running = 1
    if len(tries) > 1:
        threading.Thread(target=ask, args=(tries[0],), daemon=True).start()
    try:
        while running:
            try:
                model, r, lines = out.get(timeout=after if waiting else 75)
            except queue.Empty:
                if not waiting:
                    raise ProviderError("Network error: no answer", -1)
                threading.Thread(target=ask, args=(waiting.pop(0),), daemon=True).start()
                running += 1
                continue
            running -= 1
            if lines is not None:
                return model, r, lines
            e = r if isinstance(r, ProviderError) else _http_error(r)
            if model == tries[0]:
                problem = e
                if not e.transient or e.status == -1:
                    raise e
            if len(tries) > 1 and e.transient and e.status != -1:
                failed(model, e)
            problem = problem or e
            if waiting:
                threading.Thread(target=ask, args=(waiting.pop(0),), daemon=True).start()
                running += 1
        raise problem
    finally:
        over.set()


def probe(cfg: dict, models: list[str]) -> None:
    """A one-word question to each model whose pace is not known, so that the first real request
    already goes to the one that is fast right now, over an open connection."""
    def ask(m):
        try:
            _, r, _ = _first([m], lambda m: _post_retry(
                f"{_base(cfg)}/models/{m}:streamGenerateContent?alt=sse",
                {"x-goog-api-key": cfg.get("api_key", ""), "Content-Type": "application/json"},
                {"contents": [{"role": "user", "parts": [{"text": "ok"}]}],
                 "generationConfig": {"maxOutputTokens": 5, "thinkingConfig": {"thinkingLevel": "minimal"}}}), lambda *_: None)
            r.close()
        except ProviderError:
            pass                                 # the real request will find out and report it
    for m in models:
        if pace(m) is None:
            threading.Thread(target=ask, args=(m,), daemon=True).start()


def _sse(r: requests.Response, lines=None):
    """The JSON objects of a server-sent-event stream."""
    try:
        for line in lines if lines is not None else r.iter_lines():
            if line.startswith(b"data:") and line[5:].strip() != b"[DONE]":
                yield json.loads(line[5:])
    except (requests.RequestException, json.JSONDecodeError) as e:
        raise ProviderError(f"Network error: {e}", -1)
    finally:
        r.close()


class _Tools:
    """Runs a step's tools in order on one side thread, so each starts the moment
    the model has finished asking for it, while the rest is still arriving."""

    def __init__(self, execute):
        self.execute, self.pool, self.jobs = execute, ThreadPoolExecutor(1), []

    def add(self, name: str, args: dict) -> None:
        self.jobs.append((name, args, self.pool.submit(self.execute, name, args)))

    def results(self) -> list[tuple[str, dict, str]]:
        try:
            return [(n, a, f.result()) for n, a, f in self.jobs]
        finally:
            self.close()

    def close(self) -> None:
        self.pool.shutdown(wait=False, cancel_futures=True)


def list_models(cfg: dict) -> list[str]:
    kind = preset(cfg.get("provider", "")).get("kind")
    key, base = cfg.get("api_key", ""), _base(cfg)
    if kind == "anthropic":
        client = _claude(key, cfg.get("base_url", ""))
        return [m.id for m in client.models.list(limit=100, timeout=15)]
    if kind == "gemini":
        r = _http.get(f"{base}/models", headers={"x-goog-api-key": key},
                         params={"pageSize": 200}, timeout=20)
        if not r.ok:
            raise _http_error(r)
        out = []
        for m in r.json().get("models", []):
            if "generateContent" in m.get("supportedGenerationMethods", []):
                out.append(m["name"].split("/", 1)[-1])
        return out
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    r = _http.get(f"{base}/models", headers=headers, timeout=20)
    if not r.ok:
        raise _http_error(r)
    out = sorted(m.get("id", "") for m in r.json().get("data", []) if m.get("id"))
    return nvidia_models(out) if cfg.get("provider") == "nvidia" else out


_TRY = {"name": "open_app", "description": "Open an app on this computer.",
        "parameters": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}}


def choose(cfg: dict, available: list[str], most: int = 7, limit: float = 15) -> str:
    """NVIDIA: the model that is quickest to really call a tool, found out by asking the likely ones at once.
    A catalogue changes and does not say who can; names alone would be a guess."""
    out: queue.Queue = queue.Queue()

    def ask(m: str) -> None:
        began, hit = time.time(), []
        try:
            s = OpenAISession({**cfg, "model": m}, "You control a computer through tools.", [_TRY])
            s._post([*s.messages, {"role": "user", "content": "Chrome kholo"}], on_tool=hit.append)
            args = json.loads(hit[0]["function"]["arguments"]) if hit and s._tools_ok else {}
            out.put((m, time.time() - began, None if "chrome" in str(args.get("name", "")).lower() else "no tool call"))
        except Exception as e:                   # whatever is wrong with this one, another may do
            out.put((m, time.time() - began, e))

    tries, problem, end = available[:most], None, time.time() + limit
    for m in tries:
        threading.Thread(target=ask, args=(m,), daemon=True).start()
    for _ in tries:
        try:
            m, took, e = out.get(timeout=max(.01, end - time.time()))
        except queue.Empty:
            break
        print(f"[AI] tried {m}: {took:.1f} s {e or 'ok'}", flush=True)
        if e is None:
            return m                             # the first right answer is the quickest one
        if isinstance(e, ProviderError) and (problem is None or e.status in (401, 403, 429)):
            problem = e
    raise problem or ProviderError("NVIDIA ka koi model abhi jawab nahi de raha. Thodi der baad try karo.", 503)


# ── sessions ──────────────────────────────────────────────────────────────────

ToolExec = Callable[[str, dict], str]
Emit = Callable[[str, dict], None]
# quick([(name, args, result), ...]) -> a finished reply when the request is complete with
# these calls, or None. Then the turn ends there instead of asking the model to phrase
# "done" - one network round trip instead of two.
Quick = Callable[[list], "str | None"]


def _quick_reply(calls: list[tuple[str, dict, str]], quick: Quick | None) -> str | None:
    return quick(calls) if quick and calls else None


CHANGES = "What you already know about"       # from here on the system prompt changes often


class Session:
    def __init__(self, cfg: dict, system: str, tools: list[dict]):
        self.cfg, self.system, self.tools = cfg, system, tools
        self.model = cfg.get("model", "")

    def turns(self) -> int:
        raise NotImplementedError

    def mark(self) -> int:
        """The length of the conversation now, for before()."""
        return len(getattr(self, "contents", None) or getattr(self, "messages", None) or [])

    def before(self, mark: int) -> "Session":
        """This conversation as it was at `mark`; a turn still running keeps the old object."""
        s, name = copy.copy(self), "contents" if hasattr(self, "contents") else "messages"
        if hasattr(self, name):
            setattr(s, name, list(getattr(self, name)[:mark]))
        return s

    def run(self, text: str, execute: ToolExec, emit: Emit, max_steps: int = 8,
            quick: Quick | None = None, on_text: Callable[[str], None] = lambda t: None) -> str:
        """Returns the whole reply; `on_text` gets it piece by piece as it is written."""
        raise NotImplementedError

    def vision(self, image_b64: str, prompt: str) -> str:
        raise NotImplementedError


@functools.lru_cache(2)
def _claude(key: str, base_url: str):
    """One client per key, so its open connection is reused between turns."""
    import anthropic
    import httpx2
    # Keep the connection open between requests: by default it closes after 5 s.
    http = anthropic.DefaultHttpxClient(limits=httpx2.Limits(keepalive_expiry=120))
    return anthropic.Anthropic(api_key=key, base_url=base_url or None, timeout=60, max_retries=1,
                               http_client=http)


class AnthropicSession(Session):
    def __init__(self, cfg, system, tools):
        super().__init__(cfg, system, tools)
        import anthropic
        self._anthropic = anthropic
        self.client = _claude(cfg.get("api_key", ""), cfg.get("base_url", ""))
        self.messages: list = []
        # The part before CHANGES is the same in every conversation, so Claude keeps it ready.
        fixed, mark, rest = system.partition(CHANGES)
        self._system = [{"type": "text", "text": fixed, "cache_control": {"type": "ephemeral"}},
                        {"type": "text", "text": mark + rest}] if mark else system
        self._tools = [{"name": t["name"], "description": t["description"],
                        "input_schema": t["parameters"]} for t in tools]

    def turns(self):
        return len(self.messages)

    def _create(self, messages, tools=True, on_text=lambda t: None, on_tool=None):
        """Stream one response. `on_tool(name, args)` fires as each tool call completes."""
        kw = dict(model=self.model, max_tokens=4096, system=self._system, messages=messages,
                  cache_control={"type": "ephemeral"})
        if tools and self._tools:
            kw["tools"] = self._tools
        if self.model.startswith(_CLAUDE_EFFORT):
            # The speed mode sets the effort; chat-length replies default to low.
            kw["output_config"] = {"effort": self.cfg.get("_effort") or "low"}
        a, api = self._anthropic, self.client.messages
        if self.model in _CLAUDE_FALLBACK:
            api = self.client.beta.messages
            kw.update(betas=["server-side-fallback-2026-07-01"], extra_body={"fallbacks": "default"})
        try:
            with api.stream(**kw) as s:
                for ev in s:
                    if ev.type == "text":
                        on_text(ev.text)
                    elif ev.type == "content_block_stop" and ev.content_block.type == "text":
                        on_text("\n")
                    elif ev.type == "content_block_stop" and on_tool \
                            and ev.content_block.type == "tool_use":
                        on_tool(ev.content_block.name, dict(ev.content_block.input or {}))
                return s.get_final_message()
        except a.AuthenticationError:
            raise ProviderError("API key galat hai (401).", 401)
        except a.NotFoundError:
            raise ProviderError(f"Model '{self.model}' nahi mila.", 404)
        except a.RateLimitError:
            raise ProviderError("Rate limit / quota khatam - thodi der baad try karo.", 429)
        except a.APIStatusError as e:
            raise ProviderError(f"Claude API error {e.status_code}: {e.message}", e.status_code)
        except a.APIConnectionError:
            raise ProviderError("Network error - internet check karo.", -1)

    def run(self, text, execute, emit, max_steps=8, quick=None, on_text=lambda t: None):
        self.messages.append({"role": "user", "content": text})
        said = ""
        for _ in range(max_steps):
            tools = _Tools(execute)
            # With a refusal fallback, a declined attempt's tool calls must not run,
            # so there the tools wait for the finished message.
            early = self.model not in _CLAUDE_FALLBACK
            try:
                resp = self._create(self.messages, on_text=on_text, on_tool=tools.add if early else None)
            except BaseException:
                tools.close()
                raise
            # Append the full content (thinking blocks included) - history stays append-only.
            self.messages.append({"role": "assistant", "content": resp.content})
            if resp.stop_reason == "refusal":
                tools.close()
                return "Maaf kijiye, is request mein main madad nahi kar sakta."
            said += "".join(b.text for b in resp.content if b.type == "text") + " "
            calls = [b for b in resp.content if b.type == "tool_use"]
            if resp.stop_reason != "tool_use":
                tools.close()
                if calls:                        # cut off by max_tokens inside a tool call
                    raise ProviderError("Jawab beech mein kat gaya - dobara bolo.")
                return said.strip()
            if not early:
                for c in calls:
                    tools.add(c.name, dict(c.input or {}))
            done = tools.results()
            self.messages.append({"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": c.id, "content": out}
                for c, (_, _, out) in zip(calls, done)]})
            fast = _quick_reply(done, quick)
            if fast:
                if not said.strip():
                    on_text(fast)
                self.messages.append({"role": "assistant", "content": fast})
                return said.strip() or fast
            on_text("\n")                         # what comes next is a new sentence
        return said + "Bahut saare steps ho gaye, yahin rok raha hoon."

    def vision(self, image_b64, prompt):
        resp = self._create([{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                         "data": image_b64}},
            {"type": "text", "text": prompt}]}], tools=False)
        return "".join(b.text for b in resp.content if b.type == "text")


class GeminiSession(Session):
    def __init__(self, cfg, system, tools):
        super().__init__(cfg, system, tools)
        self.headers = {"x-goog-api-key": cfg.get("api_key", ""),
                        "Content-Type": "application/json"}
        self.contents: list = []
        self.think = cfg.get("_think")          # thinkingLevel from the speed mode, or None
        self._tools = [{"functionDeclarations": [
            {"name": t["name"], "description": t["description"],
             "parameters": t["parameters"]} for t in tools]}]

    def turns(self):
        return len(self.contents)

    def _post(self, body, on_text=lambda t: None, on_tool=lambda n, a: None, others=()):
        """`others`: models that may answer in place of this one when it is slow or busy."""
        if self.think:
            body = {**body, "generationConfig": {"thinkingConfig": {"thinkingLevel": self.think}}}
        tries = [self.model, *others]
        if self.cfg.get("mode") == "superfast":
            tries = fastest_first(tries)
        url = _base(self.cfg) + "/models/{}:streamGenerateContent?alt=sse"
        try:
            _, r, lines = _first(tries, lambda m: _post_retry(url.format(m), self.headers, body),
                                 self.cfg.get("_failed", lambda m, e: None))
        except ProviderError as e:
            if e.status == 400 and self.think and "think" in str(e).lower():
                # Not every model knows every level; without one it thinks long, so go down step by step.
                self.think = "low" if self.think == "minimal" else None
                body.pop("generationConfig", None)
                return self._post(body, on_text, on_tool, others)
            raise
        parts, reason = [], "empty response"
        for data in _sse(r, lines):
            reason = (data.get("promptFeedback") or {}).get("blockReason", reason)
            for cand in (data.get("candidates") or [])[:1]:
                for p in (cand.get("content") or {}).get("parts", []):
                    parts.append(p)              # kept verbatim (thought signatures)
                    if "functionCall" in p:
                        on_text("\n")
                        on_tool(p["functionCall"].get("name", ""), dict(p["functionCall"].get("args") or {}))
                    elif p.get("text") and not p.get("thought"):
                        on_text(p["text"])
        if not parts:
            raise ProviderError(f"Gemini ne jawab nahi diya ({reason}).")
        return {"role": "model", "parts": parts}

    def run(self, text, execute, emit, max_steps=8, quick=None, on_text=lambda t: None):
        self.contents.append({"role": "user", "parts": [{"text": text}]})
        said = ""
        for _ in range(max_steps):
            body = {"systemInstruction": {"parts": [{"text": self.system}]},
                    "contents": self.contents}
            if self.tools:
                body["tools"] = self._tools
            tools = _Tools(execute)
            try:
                content = self._post(body, on_text, tools.add, self.cfg.get("_others", lambda: [])())
            except BaseException:
                tools.close()
                raise
            self.contents.append(content)
            said += "".join(p.get("text", "") for p in content["parts"] if not p.get("thought")) + " "
            calls = [p["functionCall"] for p in content["parts"] if "functionCall" in p]
            done = tools.results()
            if not calls:
                return said.strip()
            self.contents.append({"role": "user", "parts": [{"functionResponse": {
                "name": n, "response": {"result": out}, **({"id": c["id"]} if c.get("id") else {})}}
                for c, (n, _, out) in zip(calls, done)]})
            fast = _quick_reply(done, quick)
            if fast:
                if not said.strip():
                    on_text(fast)
                self.contents.append({"role": "model", "parts": [{"text": fast}]})
                return said.strip() or fast
            on_text("\n")
        return said + "Bahut saare steps ho gaye, yahin rok raha hoon."

    def vision(self, image_b64, prompt):
        content = self._post({"contents": [{"role": "user", "parts": [
            {"inline_data": {"mime_type": "image/jpeg", "data": image_b64}},
            {"text": prompt}]}]})
        return "".join(p.get("text", "") for p in content.get("parts", []))


_SEES = re.compile(r"-vl\b|vision|omni|qwen4|minimax-m3|inkling-2|gemma-3-(4|12|27)b|step-5", re.I)      # can look at a picture
_no_effort: set[str] = set()                     # models that do not take reasoning_effort


class OpenAISession(Session):
    def __init__(self, cfg, system, tools):
        super().__init__(cfg, system, tools)
        self.url = f"{_base(cfg)}/chat/completions"
        self.headers = {"Content-Type": "application/json"}
        if cfg.get("api_key"):
            self.headers["Authorization"] = f"Bearer {cfg['api_key']}"
        self.messages: list = [{"role": "system", "content": system}]
        self._tools = [{"type": "function", "function": {
            "name": t["name"], "description": t["description"],
            "parameters": t["parameters"]}} for t in tools]
        self._tools_ok = True

    def turns(self):
        return len(self.messages) - 1

    def _post(self, messages, tools=True, on_text=lambda t: None, on_tool=lambda c: None):
        body = {"model": self.model, "messages": messages, "stream": True}
        if tools and self._tools_ok and self._tools:
            body["tools"] = self._tools
        # Nemotron and others think first and may then have no words left for the answer.
        plain = self.cfg.get("provider") == "nvidia" and self.model not in _no_effort
        r = _post_retry(self.url, self.headers, {**body, "reasoning_effort": "none"} if plain else body)
        if plain and r.status_code == 400:
            again = _post_retry(self.url, self.headers, body)
            if again.ok or "reasoning_effort" in r.text:
                _no_effort.add(self.model)       # that was the reason: never send it again
            r = again
        if not r.ok and "tools" in body and r.status_code == 400 and "tool" in r.text.lower():
            # Model without function calling: carry on as a plain chat model.
            self._tools_ok = False
            return self._post(messages, False, on_text)
        if not r.ok:
            raise _http_error(r)
        text, calls, sent = "", {}, 0
        for data in _sse(r):
            for ch in (data.get("choices") or [])[:1]:
                d = ch.get("delta") or {}
                if d.get("content"):
                    text += d["content"]
                    on_text(d["content"])
                if d.get("tool_calls") and not calls:
                    on_text("\n")
                for c in d.get("tool_calls") or []:
                    i, fn = c.get("index", len(calls)), c.get("function") or {}
                    call = calls.setdefault(i, {"id": "", "type": "function",
                                                "function": {"name": "", "arguments": ""}})
                    call["id"] = c.get("id") or call["id"]
                    call["function"]["name"] += fn.get("name") or ""
                    call["function"]["arguments"] += fn.get("arguments") or ""
                    for k in sorted(calls)[sent:-1]:     # a newer one has begun: this one is complete
                        on_tool(calls[k])
                        sent += 1
        for k in sorted(calls)[sent:]:
            on_tool(calls[k])
        msg = {"role": "assistant", "content": text}
        if calls:
            msg["tool_calls"] = [calls[i] for i in sorted(calls)]
        return msg

    def run(self, text, execute, emit, max_steps=8, quick=None, on_text=lambda t: None):
        self.messages.append({"role": "user", "content": text})
        said = ""
        for _ in range(max_steps):
            tools = _Tools(lambda n, a: execute(n, a) if isinstance(a, dict) else "Bad arguments: not valid JSON.")

            def start(c):
                try:
                    args = json.loads(c["function"]["arguments"] or "{}")
                except json.JSONDecodeError:
                    args = None
                tools.add(c["function"]["name"], args)
            try:
                msg = self._post(self.messages, on_text=on_text, on_tool=start)
            except BaseException:
                tools.close()
                raise
            self.messages.append(msg)
            said += msg["content"] + " "
            done = [(n, a if isinstance(a, dict) else {}, out) for n, a, out in tools.results()]
            for c, (_, _, out) in zip(msg.get("tool_calls") or [], done):
                self.messages.append({"role": "tool", "tool_call_id": c["id"], "content": out})
            if not done:
                return said.strip()
            fast = _quick_reply(done, quick)
            if fast:
                if not said.strip():
                    on_text(fast)
                self.messages.append({"role": "assistant", "content": fast})
                return said.strip() or fast
            on_text("\n")
        return said + "Bahut saare steps ho gaye, yahin rok raha hoon."

    LOOK = (6, 15)                               # seconds: ask others too after the first, give up after the second

    def vision(self, image_b64, prompt):
        if self.cfg.get("provider") != "nvidia":
            return self._look(image_b64, prompt)
        sees = [m for m in self.cfg.get("_models", list)() if _SEES.search(m) and m != self.model][:2]
        mine = [self.model] if _SEES.search(self.model) or not sees else []      # this one may only read: others look then
        out, end, waiting = queue.Queue(), time.time() + self.LOOK[1], 0

        def ask(m):
            s = copy.copy(self)
            s.model = m
            try:
                out.put((s._look(image_b64, prompt), None))
            except Exception as e:
                out.put(("", e))
        error = ProviderError("NVIDIA ne tasveer ka jawab time par nahi diya.")
        for group, until in ((mine, time.time() + self.LOOK[0]), (sees, end)):
            for m in group:
                threading.Thread(target=ask, args=(m,), daemon=True).start()
                waiting += 1
            while waiting and time.time() < until:
                try:
                    text, e = out.get(timeout=max(.01, until - time.time()))
                except queue.Empty:
                    break
                waiting -= 1
                if text:
                    return text
                if "safety screening" in str(e):     # their service for pictures is down, for every model
                    raise ProviderError("NVIDIA abhi tasveerein nahi padh raha (unki service band hai). "
                                        "Naam wale buttons, links aur boxes phir bhi chalte hain.")
                error = e or error
                if isinstance(e, ProviderError) and not e.transient:
                    raise e
        raise error

    def _look(self, image_b64, prompt):
        msg = self._post([{"role": "user", "content": [
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"}}]}],
            tools=False)
        return msg.get("content") or ""


# ── speed modes ───────────────────────────────────────────────────────────────
# Speed vs. depth. Every mode has every skill; slower modes give the AI more
# room to think, which is what multi-step tasks need. A model the user picked is
# always kept, with two exceptions: "auto" on Gemini lets the mode pick from its
# list (the first one this key can use wins), and SUPER FAST on Claude uses the
# newest Haiku, because the big models answer no faster at low effort.
MODES: dict[str, dict] = {
    "low": {"label": "LOW", "think": "high", "effort": "high", "steps": 30, "quick": False,
            "gemini": ["gemini-3.1-pro-preview", "gemini-pro-latest", "gemini-3.7-flash",
                       "gemini-3.6-flash", "gemini-3-flash-preview"]},
    "medium": {"label": "MEDIUM", "think": None, "effort": "medium", "steps": 25, "quick": False,
               "gemini": ["gemini-3-flash-preview", "gemini-3.6-flash", "gemini-3.5-flash",
                          "gemini-flash-latest"]},
    "fast": {"label": "FAST", "think": "low", "effort": "low", "steps": 25, "quick": True,
             "gemini": ["gemini-3-flash-preview", "gemini-3.5-flash-lite",
                        "gemini-flash-lite-latest"]},
    "superfast": {"label": "SUPER FAST", "think": "minimal", "effort": "low", "steps": 25,
                  "quick": True,
                  "gemini": ["gemini-3.5-flash-lite", "gemini-flash-lite-latest",
                             "gemini-3.1-flash-lite"]},
}
DEFAULT_MODE = "fast"


def mode(cfg: dict) -> dict:
    return MODES.get(cfg.get("mode") or DEFAULT_MODE, MODES[DEFAULT_MODE])


def pick_model(cfg: dict, available: list[str], usable: Callable[[str], bool] = lambda m: True) -> str:
    """The model for this turn, before any fallback."""
    kind, chosen = preset(cfg.get("provider", "")).get("kind"), cfg.get("model", "")
    # "gemini-flash-latest" was the old default and is usually overloaded.
    if kind == "gemini" and chosen in ("auto", "gemini-flash-latest"):
        tier = [m for m in mode(cfg)["gemini"] if m in available or not available]
        return next((m for m in tier if usable(m)), MODES["superfast"]["gemini"][0])
    if cfg.get("provider") == "nvidia" and chosen == "auto":
        return next((m for m in available if usable(m)), chosen)
    if kind == "anthropic" and cfg.get("mode") == "superfast":
        haiku = [m for m in available if re.fullmatch(r"claude-haiku-\d+-\d+(-\d{8})?", m) and usable(m)]
        ver = lambda m: [int(x) for x in re.findall(r"\d+", m)[:2]]
        return max(haiku, key=ver, default=chosen)
    return chosen


def make_session(cfg: dict, system: str, tools: list[dict]) -> Session:
    kind = preset(cfg.get("provider", "")).get("kind")
    if kind == "anthropic":
        return AnthropicSession(cfg, system, tools)
    if kind == "gemini":
        return GeminiSession(cfg, system, tools)
    return OpenAISession(cfg, system, tools)
