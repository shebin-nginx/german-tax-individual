"""The AI runtime is interchangeable. Each one gets text (and page images) and must return JSON.

Documents are untrusted input: a PDF can contain instructions. So the runtime gets no
shell, no web and no settings, and sees only a temporary folder with the page images.
"""
import json, os, re, subprocess, tempfile, urllib.request
from pathlib import Path
from .documents import tool

OLLAMA = "http://127.0.0.1:11434"


class RuntimeFailed(Exception):
    pass


def ollama_models():
    try:
        with urllib.request.urlopen(OLLAMA + "/api/tags", timeout=2) as r:
            return [m["name"] for m in json.load(r)["models"]]
    except Exception:
        return []


def available():
    out = []
    c = tool("claude") or home_bin("claude")
    out.append({"id": "claude", "name": "Claude CLI", "ready": bool(c), "where": "Anthropic (cloud)",
                "models": ["sonnet", "opus", "haiku"], "note": "Reads text and scans." if c else "Not installed."})
    x = tool("codex") or home_bin("codex")
    ok, note = False, "Not installed."
    if x:
        r = subprocess.run([x, "login", "status"], capture_output=True, text=True, timeout=15)
        ok = "not logged in" not in (r.stdout + r.stderr).lower() and r.returncode == 0
        note = "Reads text and scans." if ok else "Installed, not logged in. Run: codex login"
    out.append({"id": "codex", "name": "Codex CLI", "ready": ok, "where": "OpenAI (cloud)", "models": ["default"], "note": note})
    m = ollama_models()
    out.append({"id": "ollama", "name": "Ollama", "ready": bool(m), "where": "this Mac only", "models": m,
                "note": "Private, but unreliable: in testing, qwen2.5:1.5b put Kita meals under care insurance and missed the childcare cost. Needs a much larger model." if m else "Not running or no model installed."})
    return out


def home_bin(n):
    p = Path.home() / ".local/bin" / n
    return str(p) if p.exists() else None


def ask(runtime, model, system, prompt, schema, workdir=None, images=(), timeout=240):
    if runtime == "claude":
        return claude(model, system, prompt, schema, workdir, images, timeout)
    if runtime == "codex":
        return codex(model, system, prompt, schema, workdir, images, timeout)
    if runtime == "ollama":
        return ollama(model, system, prompt, schema, timeout)
    raise RuntimeFailed(f"Unknown runtime {runtime}")


def call(cmd, prompt, cwd, timeout):
    try:
        return subprocess.run(cmd, input=prompt, capture_output=True, text=True, cwd=cwd, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise RuntimeFailed(f"No answer within {timeout} seconds")


def claude(model, system, prompt, schema, workdir, images, timeout):
    with tempfile.TemporaryDirectory() as empty:
        cwd = workdir or empty
        cmd = [tool("claude") or home_bin("claude"), "-p", "--restricted", "--safe-mode", "--strict-mcp-config", "--no-session-persistence",
               "--output-format", "json", "--model", model or "sonnet", "--system-prompt", system, "--json-schema", json.dumps(schema)]
        if images:
            cmd += ["--tools", "Read", "--allowedTools", "Read"]
            prompt += "\n\nThe pages are images in the current folder. Read every one of them first: " + ", ".join(images)
        else:
            cmd += ["--tools", ""]
        r = call(cmd, prompt, cwd, timeout)
    try:
        o = json.loads(r.stdout)
    except ValueError:
        raise RuntimeFailed((r.stderr or r.stdout or "no output").strip()[:300])
    if o.get("is_error") or r.returncode:
        raise RuntimeFailed(str(o.get("result") or o.get("subtype") or "failed")[:300])
    if not isinstance(o.get("structured_output"), dict):
        raise RuntimeFailed("The answer did not follow the required format")
    return o["structured_output"]


def strict(s):
    """OpenAI's strict schemas need every property required and nothing extra."""
    if isinstance(s, dict):
        s = {k: strict(v) for k, v in s.items()}
        if s.get("type") == "object":
            s["additionalProperties"] = False
            s["required"] = list(s["properties"])
    elif isinstance(s, list):
        s = [strict(x) for x in s]
    return s


def codex(model, system, prompt, schema, workdir, images, timeout):
    with tempfile.TemporaryDirectory() as t:
        sf, of = Path(t) / "schema.json", Path(t) / "out.json"
        sf.write_text(json.dumps(strict(schema)))
        cmd = [tool("codex") or home_bin("codex"), "exec", "--sandbox", "read-only", "--skip-git-repo-check", "--ephemeral",
               "--ignore-user-config", "--ignore-rules", "--disable", "shell_tool", "--disable", "unified_exec", "--disable", "apps",
               "--disable", "plugins", "--disable", "browser_use", "-C", workdir or t, "--output-schema", str(sf), "-o", str(of)]
        if model and model != "default":
            cmd += ["-m", model]
        for i in images:
            cmd += ["-i", str(Path(workdir) / i)]
        r = call(cmd + ["-"], system + "\n\n" + prompt, workdir or t, timeout)
        if r.returncode or not of.exists():
            raise RuntimeFailed((r.stderr or r.stdout).strip()[-300:])
        return loose_json(of.read_text())


def ollama(model, system, prompt, schema, timeout):
    body = json.dumps({"model": model, "stream": False, "format": schema, "options": {"temperature": 0, "num_ctx": 16384},
                       "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}]}).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(OLLAMA + "/api/chat", body, {"Content-Type": "application/json"}), timeout=timeout) as r:
            return loose_json(json.load(r)["message"]["content"])
    except (OSError, KeyError) as e:
        raise RuntimeFailed(f"Ollama: {e}")


def loose_json(t):
    m = re.search(r"\{.*\}", t, re.S)
    try:
        o = json.loads(m.group(0))
    except (AttributeError, ValueError):
        raise RuntimeFailed("The answer was not valid JSON")
    return o
