"""Clientes HTTP da suíte (stdlib apenas), falando com o ambiente do compose.

Todas as perguntas e publicações passam pela borda (localhost:8000). As verificações
podem ler os instrumentos de prova: provider-fake (/admin/calls), hr-fake e a API do
Jaeger. Sem dependências externas, para o gate rodar em qualquer Python 3.12.
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request

EDGE = os.environ.get("EDGE_URL", "http://localhost:8000")
PROVIDER = os.environ.get("PROVIDER_URL", "http://localhost:8090")
HR = os.environ.get("HR_URL", "http://localhost:8091")
JAEGER = os.environ.get("JAEGER_URL", "http://localhost:16686")
SERVICE = os.environ.get("OTEL_SERVICE_NAME", "vereda-assistant")


class HttpError(Exception):
    def __init__(self, status: int, body: str):
        super().__init__(f"HTTP {status}: {body[:200]}")
        self.status = status
        self.body = body


def _request(method: str, url: str, payload: dict | None = None, timeout: float = 20.0):
    data = None
    headers = {}
    if payload is not None:
        data = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode()
            return resp.status, raw
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode()


def _json(method: str, url: str, payload: dict | None = None, headers: dict | None = None,
          timeout: float = 20.0):
    data = None
    hdrs = dict(headers or {})
    if payload is not None:
        data = json.dumps(payload).encode()
        hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read().decode() or "null")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode()
        try:
            return exc.code, json.loads(body or "null")
        except ValueError:
            return exc.code, {"_raw": body}


TOKENS = {
    "tok-ana": ("estrela", "E001"),
    "tok-carlos": ("estrela", "E002"),
    "tok-bruno": ("boreal", "B001"),
    "tok-daniela": ("boreal", "B002"),
    "tok-rh-estrela": ("estrela", None),
    "tok-rh-boreal": ("boreal", None),
}


# ---- borda (contrato do assistente) ----

def ask(token: str, question: str) -> dict:
    status, body = _json("POST", f"{EDGE}/ask", {"question": question},
                         headers={"Authorization": f"Bearer {token}"})
    if status != 200:
        raise HttpError(status, json.dumps(body))
    return body


def publish(token: str, doc_id: str, title: str, content: str, allow_422: bool = False) -> int:
    status, body = _json("POST", f"{EDGE}/admin/documents",
                         {"doc_id": doc_id, "title": title, "content": content},
                         headers={"Authorization": f"Bearer {token}"})
    if status == 422 and allow_422:
        return status
    if status not in (200,):
        raise HttpError(status, json.dumps(body))
    return status


def delete_doc(token: str, doc_id: str, allow_404: bool = True) -> int:
    status, body = _json("DELETE", f"{EDGE}/admin/documents/{doc_id}",
                         headers={"Authorization": f"Bearer {token}"})
    if status == 404 and allow_404:
        return status
    if status not in (200,):
        raise HttpError(status, json.dumps(body))
    return status


def list_docs(token: str) -> list:
    status, body = _json("GET", f"{EDGE}/admin/documents",
                        headers={"Authorization": f"Bearer {token}"})
    if status != 200:
        raise HttpError(status, json.dumps(body))
    return body


# ---- provider-fake (prova de custo/cache) ----

def provider_reset() -> None:
    _json("POST", f"{PROVIDER}/admin/reset")


def calls(last: int = 50) -> list:
    status, body = _json("GET", f"{PROVIDER}/admin/calls?last={last}")
    if status != 200:
        raise HttpError(status, json.dumps(body))
    return body


def answer_calls(last: int = 50) -> list:
    return [c for c in calls(last) if c.get("task") == "answer"]


# ---- hr-fake (fonte de verdade do colaborador) ----

def hr_reset() -> None:
    _json("POST", f"{HR}/admin/reset")


def hr_patch(tenant: str, employee: str, fields: dict) -> None:
    status, body = _json("PATCH", f"{HR}/admin/tenants/{tenant}/employees/{employee}", fields)
    if status != 200:
        raise HttpError(status, json.dumps(body))


# ---- Jaeger (prova de telemetria) ----

CPF_RE = re.compile(r"\d{3}\.\d{3}\.\d{3}-\d{2}")
SALARIES = ["4.850,00", "3.200,00", "7.400,00", "5.950,00"]


def traces_raw(limit: int = 500) -> str:
    status, raw = _request("GET", f"{JAEGER}/api/traces?service={SERVICE}&limit={limit}")
    if status != 200:
        raise HttpError(status, raw)
    return raw


def wait_for_export(seconds: float = 6.0) -> None:
    """BatchSpanProcessor exporta a cada ~1s; dá tempo de o trace chegar ao Jaeger."""
    time.sleep(seconds)


def health() -> bool:
    try:
        status, _ = _request("GET", f"{EDGE}/health", timeout=5.0)
        return status == 200
    except Exception:
        return False
