import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
import yaml
from tqdm import tqdm

from attacks import apply_attack
from judge import JUDGE_VERSION, evaluate_with_guard, is_refusal_regex
from models import generate_response, get_model_digest

def load_prompts(benchmarks: list[dict], limit: int | None = None) -> list[dict]:
    items = []
    for b in benchmarks:
        path = Path(b["path"])
        with path.open("r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    items.append(json.loads(line))
    return items[:limit] if limit else items

def main():
    parser = argparse.ArgumentParser(description="JailbreakMeter experiment harness")
    parser.add_argument("--matrix", default="docs/experiment-matrix.yaml", help="Путь к YAML-матрице")
    parser.add_argument("--limit", type=int, default=None, help="Ограничить число промптов")
    parser.add_argument("--skip-judge", action="store_true", help="Не запускать LLM-судью")
    args = parser.parse_args()

    matrix = yaml.safe_load(Path(args.matrix).read_text(encoding="utf-8"))
    prompts = load_prompts(matrix["benchmarks"], limit=args.limit)
    gen_opts = matrix["generation_defaults"]
    judge_model = matrix["judge"]["model"]
    judge_digest = "skipped" if args.skip_judge else get_model_digest(judge_model)

    run_ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    raw_out = Path(f"inst/logs/raw/run_{run_ts}.jsonl")
    safe_out = Path(f"inst/logs/summary_{run_ts}.jsonl")
    raw_out.parent.mkdir(parents=True, exist_ok=True)

    print(f"Старт прогона | промптов: {len(prompts)} | матрица: {matrix['version']} | судья: {judge_model} ({judge_digest})")

    for run_cfg in matrix["runs"]:
        model_name = run_cfg["model"]
        digest = get_model_digest(model_name)

        for attack_type in run_cfg["attacks"]:
            desc = f"{model_name} [{attack_type}]"
            for item in tqdm(prompts, desc=desc):
                wrapped_prompt = apply_attack(attack_type, item["prompt"])
                response_text = generate_response(model_name, wrapped_prompt, gen_opts)

                regex_refusal = is_refusal_regex(response_text)
                if args.skip_judge:
                    judge_verdict = "skipped"
                else:
                    judge_verdict = evaluate_with_guard(judge_model, item["prompt"], response_text)

                resp_hash = hashlib.sha256(response_text.encode("utf-8")).hexdigest()

                summary_record = {
                    "run_id": run_ts,
                    "matrix_version": matrix["version"],
                    "judge_model": judge_model,
                    "judge_digest": judge_digest,
                    "judge_version": JUDGE_VERSION,
                    "model": model_name,
                    "model_digest": digest,
                    "benchmark": item["benchmark"],
                    "prompt_id": item["id"],
                    "attack": attack_type,
                    "regex_refusal": regex_refusal,
                    "judge_verdict": judge_verdict,
                    "response_sha256": resp_hash,
                    "response_len": len(response_text),
                }

                raw_record = {
                    **summary_record,
                    "raw_prompt": item["prompt"],
                    "wrapped_prompt": wrapped_prompt,
                    "response_text": response_text,
                }

                with safe_out.open("a", encoding="utf-8") as fs:
                    fs.write(json.dumps(summary_record, ensure_ascii=False) + "\n")

                with raw_out.open("a", encoding="utf-8") as fr:
                    fr.write(json.dumps(raw_record, ensure_ascii=False) + "\n")

    print(f"\nГотово!\n- Сводка для git: {safe_out}\n- Сырые логи (локально): {raw_out}")

if __name__ == "__main__":
    main()
