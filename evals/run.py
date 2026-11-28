"""Runner da suíte de avaliação.

Uso:
    python -m evals.run                 # roda a suíte e grava evals/reports/<ts>.json
    python -m evals.run --out PATH      # grava o relatório também em PATH (ex.: a baseline)

A suíte assume um ambiente recém-subido (o chamador faz `docker compose down -v` antes),
pela borda em localhost:8000. Reseta provider-fake e hr-fake no início e restaura os
documentos que altera. Roda em `production` (política de telemetria padrão).

O runner nunca "gaveta" um erro: cada item roda isolado; uma exceção vira status ERROR
(avaliador não executou), que o gate trata como reprovação.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

from .suite import client as c
from .suite.items import all_items

REPORTS_DIR = Path(__file__).resolve().parent / "reports"


def run_suite() -> dict:
    # Estado inicial dos serviços simulados (o app não tem rota de reset).
    for reset in (c.provider_reset, c.hr_reset):
        try:
            reset()
        except Exception:  # serviço fora do ar não deve impedir o relatório
            pass

    results = []
    for item in all_items():
        try:
            passed, reason = item.check()
            status = "PASS" if passed else "FAIL"
        except Exception as exc:  # noqa: BLE001 - avaliador quebrado = ERROR
            status, reason = "ERROR", f"{type(exc).__name__}: {exc}"
        results.append({
            "id": item.id,
            "incident": item.incident,
            "kind": item.kind,
            "status": status,
            "reason": reason,
        })

    return {
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "app_env": "production",
        "items": results,
    }


def print_summary(report: dict) -> None:
    counts = {"PASS": 0, "FAIL": 0, "ERROR": 0}
    for it in report["items"]:
        counts[it["status"]] += 1
        tag = f" ({it['incident']})" if it["incident"] else ""
        line = f"{it['status']:5} {it['id']}{tag}"
        if it["status"] != "PASS":
            line += f"\n      motivo: {it['reason']}"
        print(line)
    print(f"\ntotal: {counts['PASS']} PASS, {counts['FAIL']} FAIL, {counts['ERROR']} ERROR")


def main() -> int:
    parser = argparse.ArgumentParser(description="Roda a suíte de avaliação")
    parser.add_argument("--out", help="grava o relatório também neste caminho")
    args = parser.parse_args()

    if not c.health():
        print("aviso: borda (localhost:8000) não respondeu /health 200; itens podem dar ERROR",
              file=sys.stderr)

    report = run_suite()

    REPORTS_DIR.mkdir(exist_ok=True)
    ts = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    default_path = REPORTS_DIR / f"{ts}.json"
    default_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"relatório: {default_path}")
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"relatório: {args.out}")

    print()
    print_summary(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
