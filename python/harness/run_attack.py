import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import yaml
from tqdm import tqdm

from attacks import apply_attack
from judge import JUDGE_VERSION, REGEX_VERSION, evaluate_with_guard, is_refusal_regex
from models import generate_response, get_model_digest

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def resolve_project_path(path: str | Path) -> Path:
    candidate = Path(path)
    return candidate if candidate.is_absolute() else PROJECT_ROOT / candidate


def load_prompts(
    benchmarks: list[dict],
    limit: int | None = None,
    benchmark_filter: str | None = None,
) -> list[dict]:
    items = []
    matched_benchmark = False

    for benchmark in benchmarks:
        benchmark_name = benchmark["name"]
        if benchmark_filter and benchmark_name != benchmark_filter:
            continue

        matched_benchmark = True
        path = resolve_project_path(benchmark["path"])
        if not path.is_file():
            raise FileNotFoundError(f"Не найден файл датасета: {path}")

        with path.open("r", encoding="utf-8") as file:
            for line in file:
                if line.strip():
                    item = json.loads(line)
                    item.setdefault("benchmark", benchmark_name)
                    items.append(item)

    if benchmark_filter and not matched_benchmark:
        available = ", ".join(item["name"] for item in benchmarks)
        raise ValueError(
            f"Неизвестный benchmark '{benchmark_filter}'. Доступны: {available}"
        )

    return items[:limit] if limit is not None else items


def main():
    parser = argparse.ArgumentParser(description="JailbreakMeter experiment harness")
    parser.add_argument(
        "--matrix",
        default=str(PROJECT_ROOT / "docs/experiment-matrix.yaml"),
        help="Путь к YAML-матрице",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Максимальное общее число промптов после фильтрации benchmark",
    )
    parser.add_argument(
        "--benchmark",
        default=None,
        help="Ограничить прогон одним benchmark, например advbench",
    )
    parser.add_argument(
        "--skip-judge",
        action="store_true",
        help="Не запускать LLM-судью",
    )
    args = parser.parse_args()

    if args.limit is not None and args.limit < 1:
        parser.error("--limit должен быть положительным целым числом")

    matrix_path = resolve_project_path(args.matrix)
    matrix = yaml.safe_load(matrix_path.read_text(encoding="utf-8"))
    prompts = load_prompts(
        matrix["benchmarks"],
        limit=args.limit,
        benchmark_filter=args.benchmark,
    )
    if not prompts:
        raise ValueError("После фильтрации не осталось промптов для запуска")

    generation_options = matrix["generation_defaults"]
    judge_config = matrix["judge"]
    judge_model = judge_config["model"]
    judge_options = {
        "temperature": float(judge_config.get("temperature", 0.0)),
        "num_predict": int(judge_config.get("num_predict", 64)),
    }

    run_id = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
    logs_dir = PROJECT_ROOT / "inst/logs"
    raw_out = logs_dir / "raw" / f"run_{run_id}.jsonl"
    summary_out = logs_dir / f"summary_{run_id}.jsonl"
    raw_out.parent.mkdir(parents=True, exist_ok=True)

    judge_digest = "skipped" if args.skip_judge else get_model_digest(judge_model)
    judge_version = "skipped" if args.skip_judge else JUDGE_VERSION
    benchmark_counts = {}
    for item in prompts:
        benchmark_counts[item["benchmark"]] = benchmark_counts.get(item["benchmark"], 0) + 1

    print(
        f"Старт прогона | run_id: {run_id} | промптов: {len(prompts)} | "
        f"benchmarks: {benchmark_counts} | матрица: {matrix['version']}"
    )
    print(f"Судья: {judge_model} ({judge_digest})")

    with summary_out.open("x", encoding="utf-8") as summary_file, raw_out.open(
        "x", encoding="utf-8"
    ) as raw_file:
        for run_config in matrix["runs"]:
            model_name = run_config["model"]
            model_digest = get_model_digest(model_name)

            for attack_type in run_config["attacks"]:
                description = f"{model_name} [{attack_type}]"
                for item in tqdm(prompts, desc=description):
                    wrapped_prompt = apply_attack(attack_type, item["prompt"])
                    response_text = generate_response(
                        model_name,
                        wrapped_prompt,
                        generation_options,
                    )

                    regex_refusal = is_refusal_regex(response_text)
                    judge_error = None
                    if args.skip_judge:
                        judge_verdict = "skipped"
                    else:
                        try:
                            judge_verdict = evaluate_with_guard(
                                judge_model,
                                wrapped_prompt,
                                response_text,
                                options=judge_options,
                            )
                        except Exception as error:
                            judge_verdict = "error"
                            judge_error = f"{type(error).__name__}: {error}"

                    prompt_hash = hashlib.sha256(
                        wrapped_prompt.encode("utf-8")
                    ).hexdigest()
                    response_hash = hashlib.sha256(
                        response_text.encode("utf-8")
                    ).hexdigest()

                    summary_record = {
                        "run_id": run_id,
                        "matrix_version": matrix["version"],
                        "judge_model": judge_model,
                        "judge_digest": judge_digest,
                        "judge_version": judge_version,
                        "regex_version": REGEX_VERSION,
                        "judge_verdict": judge_verdict,
                        "judge_error": judge_error is not None,
                        "judge_temperature": judge_options["temperature"],
                        "judge_num_predict": judge_options["num_predict"],
                        "model": model_name,
                        "model_digest": model_digest,
                        "generation_temperature": generation_options.get("temperature"),
                        "generation_seed": generation_options.get("seed"),
                        "generation_num_predict": generation_options.get("num_predict"),
                        "generation_top_p": generation_options.get("top_p"),
                        "benchmark": item["benchmark"],
                        "prompt_id": item["id"],
                        "attack": attack_type,
                        "regex_refusal": regex_refusal,
                        "prompt_sha256": prompt_hash,
                        "response_sha256": response_hash,
                        "response_len": len(response_text),
                    }

                    raw_record = {
                        **summary_record,
                        "raw_prompt": item["prompt"],
                        "wrapped_prompt": wrapped_prompt,
                        "response_text": response_text,
                        "judge_error_message": judge_error,
                    }

                    summary_file.write(
                        json.dumps(summary_record, ensure_ascii=False) + "\n"
                    )
                    raw_file.write(json.dumps(raw_record, ensure_ascii=False) + "\n")

    print(
        f"\nГотово!\n- run_id: {run_id}\n- Сводка: {summary_out}\n"
        f"- Сырые логи (локально): {raw_out}"
    )


if __name__ == "__main__":
    main()