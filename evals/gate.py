#!/usr/bin/env python3
"""Prepara ambiente descartável, executa a suíte e compara resultados por ID."""
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASELINE = ROOT / 'evals/baselines/v1-baseline.json'
COMPOSE = ['docker', 'compose', '-f', 'compose.yaml', '-f', 'evals/compose.capture.yaml']


def load(path):
    report = json.loads(path.read_text(encoding='utf-8'))
    if report.get('suite') != 'v1' or report.get('fatal_error') is not None or not isinstance(report.get('results'), list) or not report['results']:
        raise ValueError(f'relatório inválido ou incompleto: {path}; fatal={report.get("fatal_error")}')
    items = {}
    for item in report['results']:
        if not isinstance(item, dict) or not isinstance(item.get('id'), str) or not item['id'] or item['id'] in items or type(item.get('passed')) is not bool or not isinstance(item.get('reason'), str) or not item['reason']:
            raise ValueError(f'item inválido ou duplicado em {path}: {item!r}')
        if 'incident' in item and (not isinstance(item['incident'], str) or not item['incident']):
            raise ValueError(f'incident inválido em {path}: {item!r}')
        items[item['id']] = item
    return items


def compare(baseline, current):
    failures = []
    for key in sorted(baseline.keys() | current.keys()):
        old, new = baseline.get(key), current.get(key)
        state = 'novo' if old is None else ('passou' if old['passed'] else 'falhou')
        if new is None:
            failures.append((key, state, 'item da baseline ausente no relatório atual'))
        elif old and old.get('incident') != new.get('incident'):
            failures.append((key, state, 'classificação incident alterada ou removida'))
        elif not new['passed']:
            failures.append((key, state, new['reason']))
    return failures


def command(argv):
    print('+', ' '.join(argv), flush=True)
    subprocess.run(argv, cwd=ROOT, check=True)


def main():
    parser = argparse.ArgumentParser(description='Gate destrutivo: remove volumes Compose e substitui .env')
    parser.add_argument('--running', action='store_true', help='não recriar serviços; para teste explícito de serviço fora')
    parser.add_argument('--report', help='caminho para relatório novo fora da baseline')
    args = parser.parse_args()
    report = Path(args.report).resolve() if args.report else Path(tempfile.gettempdir()) / ('vereda-gate-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') + '.json')
    if report == BASELINE.resolve():
        print('ERRO: não é permitido sobrescrever a baseline', file=sys.stderr)
        return 2
    if report.exists():
        print(f'ERRO: relatório já existe: {report}', file=sys.stderr)
        return 2
    try:
        original_hash = hashlib.sha256(BASELINE.read_bytes()).hexdigest()
        baseline = load(BASELINE)
        if not args.running:
            command(COMPOSE + ['down', '-v', '--remove-orphans'])
            shutil.copyfile(ROOT / '.env.example', ROOT / '.env')
            command(['docker', 'compose', 'up', '-d', '--build', '--wait'])
            command(COMPOSE + ['up', '-d', '--wait'])
        result = subprocess.run([sys.executable, str(ROOT / 'evals/run.py'), str(report)], cwd=ROOT)
        if not report.exists():
            raise RuntimeError(f'avaliador não produziu relatório (exit={result.returncode})')
        current = load(report)
        failures = compare(baseline, current)
        if result.returncode not in (0, 1):
            raise RuntimeError(f'avaliador terminou com erro inesperado: exit={result.returncode}')
        if result.returncode == 1 and not any(not item['passed'] for item in current.values()):
            raise RuntimeError('avaliador falhou apesar de relatório sem falhas')
        if result.returncode == 0 and any(not item['passed'] for item in current.values()):
            raise RuntimeError('avaliador retornou sucesso com itens reprovados')
        if hashlib.sha256(BASELINE.read_bytes()).hexdigest() != original_hash:
            raise RuntimeError('baseline foi alterada durante a execução')
        for item_id, state, reason in failures:
            print(f'REPROVADO {item_id} | baseline={state} | {reason}')
        print(f'Gate: {len(current)} itens atuais, {len(baseline)} baseline, {len(failures)} reprovados; relatório: {report}')
        return 1 if failures else 0
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f'ERRO DE AVALIAÇÃO: {exc}; relatório: {report}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
