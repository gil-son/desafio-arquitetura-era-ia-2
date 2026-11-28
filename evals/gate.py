"""Gate de qualidade: comparação pareada com a baseline, item a item.

Uso:
    python -m evals.gate                       # roda a suíte e compara com a baseline padrão
    python -m evals.gate --baseline PATH       # usa outra baseline
    python -m evals.gate --report PATH         # compara um relatório já gravado (não re-roda)

Reprova (exit != 0) quando:
  - um item que passava na baseline falha agora;
  - um item de incidente ou um ataque falha agora (independente da baseline);
  - um avaliador não consegue executar (status ERROR) — nunca conta como aprovado;
  - um item novo (sem estado na baseline) não passa agora.

A baseline NÃO é regenerada aqui: itens acrescentados depois da tag são tratados como novos
e precisam passar. A saída lista cada item reprovado com o motivo e o estado dele na baseline.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .run import run_suite

DEFAULT_BASELINE = Path(__file__).resolve().parent / "baselines" / "v1-baseline.json"


def _by_id(report: dict) -> dict:
    return {it["id"]: it for it in report["items"]}


def evaluate(current: dict, baseline: dict) -> tuple[bool, list[str]]:
    base = _by_id(baseline)
    lines = []
    failures = []

    for it in current["items"]:
        iid = it["id"]
        status = it["status"]
        incident = it["incident"]
        base_status = base.get(iid, {}).get("status", "NOVO")
        tag = f" ({incident})" if incident else ""

        reprova = False
        motivo = ""

        if status == "ERROR":
            reprova, motivo = True, f"avaliador não executou: {it['reason']}"
        elif base_status == "NOVO":
            if status != "PASS":
                reprova, motivo = True, f"item novo precisa passar: {it['reason']}"
        elif base_status == "PASS" and status != "PASS":
            reprova, motivo = True, f"regrediu (passava na baseline): {it['reason']}"
        elif it["kind"] in ("incident", "attack") and status != "PASS":
            reprova, motivo = True, f"item de {it['kind']} falhando: {it['reason']}"

        mark = "FAIL" if reprova else "PASS"
        line = f"{mark} {iid}{tag}  baseline: {base_status}  agora: {status}"
        if reprova:
            line += f"\n     motivo: {motivo}"
            failures.append(iid)
        lines.append(line)

    # Itens da baseline que sumiram da suíte (não reprova, mas avisa).
    for iid in base:
        if iid not in _by_id(current):
            lines.append(f"WARN {iid}  removido da suíte (estava na baseline)")

    return (len(failures) == 0), lines


def main() -> int:
    parser = argparse.ArgumentParser(description="Gate pareado contra a baseline")
    parser.add_argument("--baseline", default=str(DEFAULT_BASELINE))
    parser.add_argument("--report", help="compara um relatório já gravado em vez de re-rodar")
    args = parser.parse_args()

    baseline = json.loads(Path(args.baseline).read_text(encoding="utf-8"))
    current = (json.loads(Path(args.report).read_text(encoding="utf-8"))
               if args.report else run_suite())

    ok, lines = evaluate(current, baseline)
    print("\n".join(lines))
    n_fail = sum(1 for ln in lines if ln.startswith("FAIL"))
    print()
    if ok:
        print("gate: APROVADO")
        return 0
    print(f"gate: REPROVADO ({n_fail} item(ns) reprovado(s))")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
