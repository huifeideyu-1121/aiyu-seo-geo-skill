#!/usr/bin/env python3
"""选品调研 Skill - 状态管理工具

每次 Skill 启动时创建/重置 state.json
每次 API 调用记录成功/失败
最终生成数据完整度报告
"""
import json
import sys
from datetime import datetime
from pathlib import Path

STATE_DIR = Path.home() / ".claude" / "skills" / "【AI与鱼】SEO-GEO诊断" / "state"
STATE_DIR.mkdir(exist_ok=True, parents=True)


def get_state_path(session_id):
    return STATE_DIR / f"{session_id}.json"


def init_state(session_id, mode, keyword, store_profile=None):
    state = {
        "session_id": session_id,
        "started_at": datetime.now().isoformat(),
        "mode": mode,
        "keyword": keyword,
        "store_profile": store_profile,
        "expected_sources": [],
        "available_sources": [],
        "stage_records": {},
        "stage_outputs": {},
        "scores": {},
        "costs": {
            "by_source": {},
            "total_pay_per_call_usd": 0.0,
            "subscription_dependencies": [],
        },
        "total_completeness_pct": 0,
    }
    path = get_state_path(session_id)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    return state


def record_api_call(session_id, stage, source, status, error=None, data=None,
                    cost_usd=None, cost_note=None, is_subscription=False):
    """status: 'success' | 'failed' | 'skipped'

    成本记录（仅在 status='success' 且 cost_usd 不为 None 时生效）：
      cost_usd: 本次调用的精确或估算成本（USD）。免费源传 0.0；按量付费传具体值。
      cost_note: 成本说明（如 'DataforSEO API 精确返回' 'Apify actor 估算'）
      is_subscription: True = 该源由月度订阅覆盖，cost_usd 应传 0 + 在 cost_note 里写"订阅覆盖（XX/月）"
    """
    path = get_state_path(session_id)
    if not path.exists():
        print(f"❌ State not found: {session_id}. Run init first.", file=sys.stderr)
        sys.exit(1)

    with open(path, encoding="utf-8") as f:
        state = json.load(f)

    # 调用记录
    if stage not in state["stage_records"]:
        state["stage_records"][stage] = {
            "expected_calls": 0,
            "succeeded": 0,
            "failed": 0,
            "skipped": 0,
            "failures": [],
        }

    rec = state["stage_records"][stage]
    rec["expected_calls"] += 1

    if status == "success":
        rec["succeeded"] += 1
    elif status == "failed":
        rec["failed"] += 1
        if error:
            rec["failures"].append(f"{source}: {error}")
    elif status == "skipped":
        rec["skipped"] += 1

    # 数据输出
    if data is not None:
        if stage not in state["stage_outputs"]:
            state["stage_outputs"][stage] = {}
        state["stage_outputs"][stage][source] = data

    # 成本记录（兼容旧 state 没有 costs 字段）
    if "costs" not in state:
        state["costs"] = {"by_source": {}, "total_pay_per_call_usd": 0.0, "subscription_dependencies": []}

    if status == "success" and cost_usd is not None:
        if source not in state["costs"]["by_source"]:
            state["costs"]["by_source"][source] = {
                "calls": 0,
                "subtotal_usd": 0.0,
                "note": cost_note or "",
                "is_subscription": is_subscription,
            }
        s = state["costs"]["by_source"][source]
        s["calls"] += 1
        s["subtotal_usd"] = round(s["subtotal_usd"] + float(cost_usd), 4)
        if cost_note:
            s["note"] = cost_note

        # 更新总成本（订阅覆盖的不算入按量付费总和）
        if not is_subscription:
            state["costs"]["total_pay_per_call_usd"] = round(
                state["costs"]["total_pay_per_call_usd"] + float(cost_usd), 4
            )
        else:
            # 记录订阅依赖（去重）
            if cost_note and cost_note not in state["costs"]["subscription_dependencies"]:
                state["costs"]["subscription_dependencies"].append(cost_note)

    with open(path, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


def set_score(session_id, dimension, score, reasoning=""):
    """记录某个维度的评分 (1-5) 和推理"""
    path = get_state_path(session_id)
    with open(path, encoding="utf-8") as f:
        state = json.load(f)

    state["scores"][dimension] = {
        "score": score,
        "reasoning": reasoning,
        "recorded_at": datetime.now().isoformat(),
    }

    with open(path, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


def compute_completeness(session_id):
    path = get_state_path(session_id)
    with open(path, encoding="utf-8") as f:
        state = json.load(f)

    total_expected = 0
    total_succeeded = 0
    for stage, rec in state["stage_records"].items():
        total_expected += rec["expected_calls"]
        total_succeeded += rec["succeeded"]

    pct = 0 if total_expected == 0 else int(total_succeeded / total_expected * 100)

    state["total_completeness_pct"] = pct
    with open(path, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)

    return pct


def get_state(session_id):
    path = get_state_path(session_id)
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def list_sessions():
    return sorted([p.stem for p in STATE_DIR.glob("*.json")])


def main():
    if len(sys.argv) < 2:
        print("Usage:")
        print("  state_helpers.py init <session_id> <mode> <keyword>")
        print("  state_helpers.py record <session_id> <stage> <source> <status> [error]")
        print("  state_helpers.py score <session_id> <dimension> <score> [reasoning]")
        print("  state_helpers.py completeness <session_id>")
        print("  state_helpers.py show <session_id>")
        print("  state_helpers.py list")
        sys.exit(1)

    cmd = sys.argv[1]

    if cmd == "init":
        if len(sys.argv) < 5:
            print("init requires: <session_id> <mode> <keyword>", file=sys.stderr)
            sys.exit(1)
        init_state(sys.argv[2], sys.argv[3], sys.argv[4])
        print(f"✅ State initialized: {sys.argv[2]}")

    elif cmd == "record":
        if len(sys.argv) < 6:
            print("record requires: <session_id> <stage> <source> <status>", file=sys.stderr)
            sys.exit(1)
        error = sys.argv[6] if len(sys.argv) > 6 else None
        record_api_call(sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5], error=error)
        print(f"✅ Recorded: {sys.argv[3]}/{sys.argv[4]} = {sys.argv[5]}")

    elif cmd == "score":
        if len(sys.argv) < 5:
            print("score requires: <session_id> <dimension> <score>", file=sys.stderr)
            sys.exit(1)
        reasoning = sys.argv[5] if len(sys.argv) > 5 else ""
        set_score(sys.argv[2], sys.argv[3], int(sys.argv[4]), reasoning)
        print(f"✅ Score set: {sys.argv[3]} = {sys.argv[4]}")

    elif cmd == "completeness":
        pct = compute_completeness(sys.argv[2])
        print(f"{pct}%")

    elif cmd == "show":
        state = get_state(sys.argv[2])
        print(json.dumps(state, ensure_ascii=False, indent=2))

    elif cmd == "list":
        for sid in list_sessions():
            print(sid)

    else:
        print(f"Unknown command: {cmd}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
