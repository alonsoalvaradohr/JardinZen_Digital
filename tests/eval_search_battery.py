#!/usr/bin/env python3
"""
Batería de evaluación reproducible del motor de búsqueda nativo JZ-024 / JZ-033.
Evalúa 50 consultas ground truth: exactas, técnicas, referencias cruzadas, extensiones y abstención.
Compara sistemáticamente el modo 'lexical' frente al modo 'hybrid'.
Calcula métricas clave:
- Recall@5
- MRR@5 (Mean Reciprocal Rank @ 5)
- Abstention Rate (precisión en consultas negativas)
- Latencias (p50, p95, avg, max)
Genera el informe JSON canónico en tests/search_eval_results.json.
"""
from __future__ import annotations

import json
import time
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import brain

BENCHMARK_QUERIES = [
    # 1-10: Términos exactos y controladores de hardware
    {"query": "DM556", "expected_contains": "DM556", "category": "exact_hardware", "should_find": True},
    {"query": "DM556 micropasos", "expected_contains": "DM556", "category": "exact_hardware", "should_find": True},
    {"query": "MAX31865", "expected_contains": "MAX31865", "category": "exact_hardware", "should_find": True},
    {"query": "MAX31865 PT1000", "expected_contains": "MAX31865", "category": "exact_hardware", "should_find": True},
    {"query": "NEMA14", "expected_contains": "NEMA", "category": "exact_hardware", "should_find": True},
    {"query": "Leadshine", "expected_contains": "DM556", "category": "exact_hardware", "should_find": True},
    {"query": "VL53L1X", "expected_contains": "VL53L1X", "category": "exact_hardware", "should_find": True},
    {"query": "Ardbox Relay", "expected_contains": "Ardbox", "category": "exact_hardware", "should_find": True},
    {"query": "CryoDockLogger", "expected_contains": "CryoDock", "category": "exact_hardware", "should_find": True},
    {"query": "DannyBoot", "expected_contains": "Danny", "category": "exact_hardware", "should_find": True},

    # 11-20: Conceptos técnicos y robótica
    {"query": "calibracion de motor", "expected_contains": "motor", "category": "technical_concept", "should_find": True},
    {"query": "calibracion sensor laser ToF", "expected_contains": "VL53L1X", "category": "technical_concept", "should_find": True},
    {"query": "control de movimiento industrial", "expected_contains": "movimiento", "category": "technical_concept", "should_find": True},
    {"query": "actuador lineal", "expected_contains": "Ardbox", "category": "technical_concept", "should_find": True},
    {"query": "cinematica inversa robot", "expected_contains": "kinematics", "category": "technical_concept", "should_find": True},
    {"query": "firmware platformio", "expected_contains": "platformio", "category": "technical_concept", "should_find": True},
    {"query": "guia de comandos DaniBot", "expected_contains": "dannybot", "category": "technical_concept", "should_find": True},
    {"query": "lectura sensor criogenico", "expected_contains": "Cryo", "category": "technical_concept", "should_find": True},
    {"query": "microstepping driver", "expected_contains": "DM556", "category": "technical_concept", "should_find": True},
    {"query": "interrupcion hardware PCBA", "expected_contains": "PCBA", "category": "technical_concept", "should_find": True},

    # 21-30: Arquitectura de software y agentes
    {"query": "JardinZen", "expected_contains": "JardinZen", "category": "agent_software", "should_find": True},
    {"query": "¿Qué es JardinZen?", "expected_contains": "JardinZen", "category": "agent_software", "should_find": True},
    {"query": "Antigravity CLI", "expected_contains": "Antigravity", "category": "agent_software", "should_find": True},
    {"query": "Codex sandbox", "expected_contains": "codex", "category": "agent_software", "should_find": True},
    {"query": "tarea programada Jardinero", "expected_contains": "JardinZen", "category": "agent_software", "should_find": True},
    {"query": "DETENER.cmd", "expected_contains": "DETENER", "category": "agent_software", "should_find": True},
    {"query": "INICIAR.ps1", "expected_contains": "INICIAR", "category": "agent_software", "should_find": True},
    {"query": "runtime.json", "expected_contains": "runtime.json", "category": "agent_software", "should_find": True},
    {"query": "mcp_server", "expected_contains": "mcp", "category": "agent_software", "should_find": True},
    {"query": "harness CRAIA", "expected_contains": "CRAI", "category": "agent_software", "should_find": True},

    # 31-40: Referencias cruzadas y proyectos institucionales
    {"query": "Fundación UCR LABOT", "expected_contains": "LABOT", "category": "cross_project", "should_find": True},
    {"query": "contrato de otorgamiento de fondos", "expected_contains": "contrato", "category": "cross_project", "should_find": True},
    {"query": "KinetiX transicion tecnologica Capris", "expected_contains": "KinetiX", "category": "cross_project", "should_find": True},
    {"query": "BIMS LIMS biobanco", "expected_contains": "BIMS", "category": "cross_project", "should_find": True},
    {"query": "Data Matrix reader", "expected_contains": "Matrix", "category": "cross_project", "should_find": True},
    {"query": "planificacion proyecto LABOT", "expected_contains": "LABOT", "category": "cross_project", "should_find": True},
    {"query": "scan bridge technical specification", "expected_contains": "scan-bridge", "category": "cross_project", "should_find": True},
    {"query": "Carcasa sistema escaneo", "expected_contains": "escaneo", "category": "cross_project", "should_find": True},
    {"query": "informe mensual ingenieria", "expected_contains": "informe", "category": "cross_project", "should_find": True},
    {"query": "CryoDockLogger.ino", "expected_contains": "CryoDockLogger", "category": "cross_project", "should_find": True},

    # 41-45: Nombres de archivo simbólicos y rutas directas
    {"query": ".jardinzen_root.json", "expected_contains": "jardinzen_root", "category": "symbolic_path", "should_find": True},
    {"query": "BUSCAR.cmd", "expected_contains": "BUSCAR", "category": "symbolic_path", "should_find": True},
    {"query": "Manual_técnico_de_motor.txt", "expected_contains": "Manual", "category": "symbolic_path", "should_find": True},
    {"query": "C:\\Users\\alons\\JardinZen\\.jardinzen_root.json", "expected_contains": "jardinzen_root", "category": "symbolic_path", "should_find": True},
    {"query": "SKILL.md", "expected_contains": "SKILL", "category": "symbolic_path", "should_find": True},

    # 46-50: Consultas de abstención (términos inexistentes o sin sentido que no deben devolver falsos positivos)
    {"query": "xyz_palabra_inexistente_999", "expected_contains": None, "category": "abstention", "should_find": False},
    {"query": "qwerty123456789_nonexistent_token", "expected_contains": None, "category": "abstention", "should_find": False},
    {"query": "zzzzzz_fake_project_hash_00000", "expected_contains": None, "category": "abstention", "should_find": False},
    {"query": "supercalifragilisticoespialidoso_fake", "expected_contains": None, "category": "abstention", "should_find": False},
    {"query": "alons_crypto_wallet_private_key_xyz", "expected_contains": None, "category": "abstention", "should_find": False}
]


def evaluate_mode(mode: str) -> dict:
    print(f"\n=== Evaluando Modo '{mode.upper()}' ({len(BENCHMARK_QUERIES)} consultas) ===", flush=True)
    results_log = []
    hits_at_5 = 0
    rr_sum = 0.0
    correct_abstentions = 0
    total_eval_queries = 0
    total_abstention_queries = 0
    latencies = []

    for i, item in enumerate(BENCHMARK_QUERIES, 1):
        q = item["query"]
        expected = item["expected_contains"]
        should_find = item["should_find"]
        cat = item["category"]

        t0 = time.monotonic()
        res = brain.search(q, limit=5, mode=mode)
        latency = time.monotonic() - t0
        latencies.append(latency)

        hits = res.get("results", [])
        found_expected = False
        match_rank = None
        top_name = hits[0]["name"] if hits else "NINGUNO"
        top_score = hits[0]["score"] if hits else 0.0

        if should_find:
            total_eval_queries += 1
            for rank_idx, h in enumerate(hits[:5], 1):
                full_text = (h.get("name", "") + " " + h.get("path", "") + " " + h.get("snippet", "")).casefold()
                if expected and expected.casefold() in full_text:
                    found_expected = True
                    match_rank = rank_idx
                    break
            if found_expected and match_rank:
                hits_at_5 += 1
                rr_sum += 1.0 / match_rank
            status_mark = "PASS" if found_expected else "FAIL"
            print(f"[{status_mark}] ({latency:.2f}s, {mode}) '{q}' -> Top: {top_name} (Score: {top_score:.4f})", flush=True)
        else:
            total_abstention_queries += 1
            is_abstention = res.get("abstention", False) or len(hits) == 0
            if is_abstention:
                correct_abstentions += 1
                status_mark = "PASS"
            else:
                status_mark = "WARN"
            print(f"[{status_mark}] ({latency:.2f}s) Abstención '{q}' -> Abstention: {is_abstention}, Hits: {len(hits)}", flush=True)

        results_log.append({
            "query": q,
            "category": cat,
            "latency": latency,
            "mode": mode,
            "top_hit": top_name,
            "top_score": top_score,
            "status": status_mark,
            "match_rank": match_rank
        })

    latencies_sorted = sorted(latencies)
    p50 = latencies_sorted[int(len(latencies_sorted) * 0.50)]
    p95 = latencies_sorted[int(len(latencies_sorted) * 0.95)]
    avg_latency = sum(latencies) / len(latencies) if latencies else 0.0
    max_latency = max(latencies) if latencies else 0.0

    recall_at_5 = (hits_at_5 / total_eval_queries) if total_eval_queries else 0.0
    mrr_at_5 = (rr_sum / total_eval_queries) if total_eval_queries else 0.0
    abstention_rate = (correct_abstentions / total_abstention_queries) if total_abstention_queries else 0.0

    print(f"\n--- Resumen Modo {mode.upper()} ---", flush=True)
    print(f"Recall@5: {hits_at_5}/{total_eval_queries} ({recall_at_5:.1%})", flush=True)
    print(f"MRR@5: {mrr_at_5:.4f}", flush=True)
    print(f"Abstención correcta: {correct_abstentions}/{total_abstention_queries} ({abstention_rate:.1%})", flush=True)
    print(f"Latencia avg: {avg_latency:.2f}s, p50: {p50:.2f}s, p95: {p95:.2f}s, max: {max_latency:.2f}s", flush=True)

    return {
        "mode": mode,
        "total_queries": len(BENCHMARK_QUERIES),
        "ground_truth_queries": total_eval_queries,
        "hits_at_5": hits_at_5,
        "recall_at_5": recall_at_5,
        "mrr_at_5": mrr_at_5,
        "abstention_queries": total_abstention_queries,
        "correct_abstentions": correct_abstentions,
        "abstention_rate": abstention_rate,
        "latency_avg_s": avg_latency,
        "latency_p50_s": p50,
        "latency_p95_s": p95,
        "latency_max_s": max_latency,
        "details": results_log
    }


def run_benchmark():
    print(f"--- Iniciando Batería de Evaluación Comparativa JZ-033 ({len(BENCHMARK_QUERIES)} consultas) ---\n")
    lexical_eval = evaluate_mode("lexical")
    hybrid_eval = evaluate_mode("hybrid")

    full_report = {
        "benchmark_version": "JZ-033",
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "total_queries": len(BENCHMARK_QUERIES),
        "lexical": lexical_eval,
        "hybrid": hybrid_eval,
        "comparison": {
            "recall_delta": hybrid_eval["recall_at_5"] - lexical_eval["recall_at_5"],
            "mrr_delta": hybrid_eval["mrr_at_5"] - lexical_eval["mrr_at_5"],
            "abstention_rate_match": hybrid_eval["abstention_rate"] == 1.0 and lexical_eval["abstention_rate"] == 1.0,
            "hybrid_wins_or_ties": hybrid_eval["recall_at_5"] >= lexical_eval["recall_at_5"]
        }
    }

    out_file = Path("tests/search_eval_results.json")
    out_file.write_text(json.dumps(full_report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\n[OK] Resultados guardados en {out_file}", flush=True)
    return full_report


if __name__ == "__main__":
    run_benchmark()
