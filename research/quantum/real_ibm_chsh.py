#!/usr/bin/env python3
"""IBM Quantum QPU-only CHSH experiment. NO local simulation fallback.

Requires explicit operator opt-in, IBM Cloud Quantum instance credentials and a
named non-simulator backend. Submission can incur paid usage; not auto-triggered.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from datetime import datetime, timezone
from pathlib import Path


def dump(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def correlation(counts: dict[str, int]) -> float:
    total = sum(counts.values())
    if total <= 0:
        raise ValueError("Empty QPU measurement result")
    if any(key not in ("00", "01", "10", "11") for key in counts):
        raise ValueError("Expected exactly two measured qubits")
    return sum((1 if bits[0] == bits[1] else -1) * n
               for bits, n in counts.items()) / total


def experiment_circuits():
    from qiskit import QuantumCircuit

    # Bell |Phi+> measured in the X-Z plane; ideal CHSH = 2 sqrt(2).
    settings = [
        ("A0_B0", 0.0, math.pi / 4),
        ("A0_B1", 0.0, -math.pi / 4),
        ("A1_B0", math.pi / 2, math.pi / 4),
        ("A1_B1", math.pi / 2, -math.pi / 4),
    ]
    circuits = []
    for _, alice, bob in settings:
        qc = QuantumCircuit(2)
        qc.h(0)
        qc.cx(0, 1)
        qc.ry(-alice, 0)
        qc.ry(-bob, 1)
        qc.measure_all()
        circuits.append(qc)
    return settings, circuits


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=Path("out/research/quantum"))
    parser.add_argument("--shots", type=int, default=256)
    parser.add_argument("--retrieve-job-id", default="")
    args = parser.parse_args()
    if os.environ.get("CONFIRM_REAL_QPU") != "RUN_REAL_QPU":
        parser.error("Physical-QPU usage requires CONFIRM_REAL_QPU=RUN_REAL_QPU")
    if not 64 <= args.shots <= 1024:
        parser.error("shots must be 64..1024 (bounded-cost experiment)")
    token = os.environ.get("QISKIT_IBM_TOKEN")
    instance = os.environ.get("QISKIT_IBM_INSTANCE")
    backend_name = os.environ.get("IBM_BACKEND")
    if not token or not instance or not backend_name:
        parser.error("Set QISKIT_IBM_TOKEN, QISKIT_IBM_INSTANCE and IBM_BACKEND")
    if "simulator" in backend_name.lower() or "fake" in backend_name.lower():
        parser.error("Simulation backends are forbidden for this experiment")

    from qiskit.transpiler import generate_preset_pass_manager
    from qiskit_ibm_runtime import QiskitRuntimeService, SamplerV2 as Sampler

    service = QiskitRuntimeService(
        channel="ibm_quantum_platform", token=token, instance=instance
    )
    backend = service.backend(backend_name)
    if bool(getattr(backend.configuration(), "simulator", False)):
        parser.error("Selected backend is a simulator; only physical QPUs allowed")
    if backend.num_qubits < 2:
        parser.error("Selected backend needs at least 2 qubits")
    args.out.mkdir(parents=True, exist_ok=True)

    settings, circuits = experiment_circuits()
    if args.retrieve_job_id:
        job = service.job(args.retrieve_job_id)
    else:
        manager = generate_preset_pass_manager(optimization_level=1, backend=backend)
        isa_circuits = manager.run(circuits)
        sampler = Sampler(mode=backend)
        # A deliberate REAL QPU submission. Never executed in CI automatically.
        job = sampler.run(isa_circuits, shots=args.shots)
    job_id = job.job_id()
    dump(args.out / "job_submission.json", {
        "job_id": job_id,
        "backend": backend.name,
        "kind": "IBM physical quantum hardware",
        "submitted_or_retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": str(job.status()),
        "source": "https://quantum.cloud.ibm.com/docs/en/guides/get-started-with-sampler",
        "note": "Job may queue. Re-run in retrieve mode using the job_id to obtain result.",
    })
    print(f"QPU job id: {job_id}; backend: {backend.name}", flush=True)

    # Queue can exceed Actions timeout; submission artifact is written first.
    result = job.result()
    correlations = {}
    raw_counts = {}
    for i, (label, _, _) in enumerate(settings):
        counts = {str(k): int(v) for k, v in result[i].data.meas.get_counts().items()}
        correlations[label] = correlation(counts)
        raw_counts[label] = counts
    chsh = (
        correlations["A0_B0"] + correlations["A0_B1"]
        + correlations["A1_B0"] - correlations["A1_B1"]
    )
    report = {
        "job_id": job_id, "backend": backend.name,
        "backend_kind": "real IBM QPU (explicitly checked)",
        "settings": {label: {"alice_radians": a, "bob_radians": b}
                     for label, a, b in settings},
        "counts": raw_counts,
        "observed_correlations": correlations,
        "observed_CHSH_S": chsh,
        "ideal_QM_S": 2 * math.sqrt(2),
        "classical_bound": 2,
        "note": "Finite shots and noise can reduce S. No claim of quantum advantage.",
        "measured_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    dump(args.out / "observed_chsh.json", report)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        # Never print authentication configuration or service tokens.
        print("Quantum run failed; inspect IBM Quantum job dashboard. "
              f"Error type: {type(error).__name__}", file=sys.stderr)
        raise SystemExit(1)
