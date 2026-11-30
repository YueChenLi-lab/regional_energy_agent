"""Compare serial and bounded process recourse on identical offline inputs."""
import argparse
import json
import math
import os
from pathlib import Path
import subprocess
import sys
from time import perf_counter

from .agent import EnergyAgent
from .counterfactual import digest
from .data import make_demo_task
from .regret import RegretRequest, available_candidates, default_scenarios, evaluate_minimax_regret
from .schemas import SolverOptions


def write(path,value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")


def worker(args):
    req = RegretRequest.model_validate_json(args.request.read_bytes())
    payload = req.model_dump(mode="json")
    payload.update(workers=args.workers,solver_threads=args.threads,output_dir=str(args.output/"matrix"))
    req = RegretRequest.model_validate(payload)
    started = perf_counter()
    result = evaluate_minimax_regret(req)
    wall = perf_counter()-started
    times = sorted(cell.task_elapsed_seconds for cell in result.cells if cell.task_elapsed_seconds is not None)
    write(args.output/"sample.json",{
        "wall_seconds":wall,"throughput_cells_per_second":len(times)/wall,
        "p95_task_seconds":times[math.ceil(.95*len(times))-1] if times else None,
        "completed_cells":len(times),"analysis":result.analysis.status,"recommended_ids":result.analysis.recommended_ids,
        "cells":[{"candidate":c.candidate_id,"scenario":c.scenario_id,"status":c.feasibility,
                  "solver_status":c.solver_status,"cost_yuan":c.cost_yuan,"emissions_kg":c.emissions_kg,
                  "verified":bool(c.validation and c.validation.valid)} for c in result.cells],
        "input_sha256":result.input_sha256,"execution":result.execution,
    })


def equivalent(reference, observed, tolerance):
    if any(reference[k]!=observed[k] for k in ("input_sha256","analysis","recommended_ids")):
        return False
    if len(reference["cells"])!=len(observed["cells"]):
        return False
    for expected, actual in zip(reference["cells"],observed["cells"]):
        if any(expected[k]!=actual[k] for k in ("candidate","scenario","status","solver_status","verified")):
            return False
        for key in ("cost_yuan","emissions_kg"):
            left,right = expected[key],actual[key]
            if left is None or right is None:
                if left != right:
                    return False
            elif not math.isclose(left,right,abs_tol=tolerance,rel_tol=0):
                return False
    return True


def benchmark(args):
    output = args.output.resolve()
    output.mkdir(parents=True,exist_ok=False)
    single,total = (20,180) if args.annual else (5,60)
    if args.annual:
        from .annual import build_annual_case
        task = build_annual_case(heat=True,bundle_dir=Path("examples/shanghai_2017"),
                                 retain_flagged_jumps=True,budget=10000000)
        task.planning_mode = "candidates"
    else:
        task = make_demo_task(seed=42,hours=24)
    base = EnergyAgent(output/"base",SolverOptions(time_limit_seconds=single)).run(task)
    selections = available_candidates(base)[:2 if args.annual else 3]
    scenarios = default_scenarios()
    if args.annual:
        scenarios = [scenarios[i] for i in (0,1,3)]
    req = RegretRequest(
        request_id="identical-offline-case",baseline=base,base_run_id=base.run_id,
        input_version=base.input_version,input_sha256=digest(base.task),candidates=selections,scenarios=scenarios,
        cost_basis="npv" if args.annual else "period_energy",confirm_large_annual=args.annual,
        single_solve_seconds=single,total_seconds=total,max_solver_calls=len(selections)*len(scenarios),
    )
    request = output/"request.json"
    request.write_text(req.model_dump_json(indent=2),encoding="utf-8")
    strategies = [(1,None), (min(2,os.cpu_count() or 1),1)]
    if (os.cpu_count() or 1)>=4:
        strategies.append((2,2))
    rows = []
    reference = None
    for run_index in range(args.repeats):
        for workers,threads in strategies:
            root = output/f"sample-{run_index+1}-{workers}-{threads or 'default'}"
            root.mkdir()
            command = [sys.executable,"-m","energy_agent.regret_benchmark","--request",str(request),
                       "--output",str(root),"--workers",str(workers)]
            if threads is not None:
                command.extend(("--threads",str(threads)))
            started = perf_counter()
            subprocess.run(command,check=True)
            process_wall = perf_counter()-started
            sample = json.loads((root/"sample.json").read_text(encoding="utf-8"))
            if reference is None:
                reference = sample
            rows.append(dict(sample,sample=run_index+1,workers=workers,threads=threads,
                             process_wall_seconds=process_wall,equivalent=equivalent(reference,sample,req.cost_tolerance_yuan)))
    write(output/"benchmark.json",rows)
    lines = ["# 多情景求解并发实验","",f"时段 {len(task.data.timestamps)} 小时，{len(selections)} 配置 × {len(scenarios)} 情景。",
             "墙钟含批次排程、进程池启动及归档。P95 由已返回单元的任务用时计算。内存为独立进程峰值工作集或 RSS。",
             "","| 次数 | 进程 | HiGHS线程 | 墙钟秒 | 单元/秒 | P95秒 | 父峰值MiB | 最大子峰值MiB | 结果一致 |",
             "|---:|---:|---:|---:|---:|---:|---:|---:|---|"]

    def mib(value):
        return f"{value/1024**2:.1f}" if value is not None else "—"

    for row in rows:
        info = row["execution"]
        p95 = row["p95_task_seconds"]
        p95_text = f"{p95:.4f}" if p95 is not None else "—"
        lines.append(f"| {row['sample']} | {row['workers']} | {row['threads'] or '默认'} | {row['wall_seconds']:.3f} | "
                     f"{row['throughput_cells_per_second']:.2f} | {p95_text} | {mib(info['parent_peak_bytes'])} | "
                     f"{mib(max(info['worker_peak_bytes'],default=None))} | {row['equivalent']} |")
    (output/"benchmark.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    print(output/"benchmark.md")
    return int(not all(row["equivalent"] and row["completed_cells"]==req.max_solver_calls for row in rows))


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--request",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--workers",type=int,required=True)
    parser.add_argument("--threads",type=int)
    worker(parser.parse_args())
