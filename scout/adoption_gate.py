"""自己生成したプロンプトやツールの変更を、ベースラインと比べて採用するか決める。

過去の評価スコアと試行回数だけを使い、外部通信やモデル呼び出しはしない。
改善幅がしきい値以上で、両方の試行回数が足りるときだけ採用する。
退行・証拠不足・改善不足は保留（hold）にする（fail-closed）。
"""
import math
import statistics
from collections.abc import Mapping, Sequence


def _summary(value):
    """スコアの列、または {"mean": x, "n": y} から (平均, 試行回数) を取り出す。"""
    if isinstance(value, Mapping):
        mean = value.get("mean", value.get("score"))
        n = value.get("n", value.get("trials", value.get("samples")))
        try:
            mean, n = float(mean), int(n)
        except (TypeError, ValueError):
            return None, 0
        if n < 0 or not math.isfinite(mean):
            return None, 0
        return mean, n
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        scores = []
        for item in value:
            try:
                score = float(item)
            except (TypeError, ValueError):
                return None, 0
            if not math.isfinite(score):
                return None, 0
            scores.append(score)
        if not scores:
            return None, 0
        return statistics.fmean(scores), len(scores)
    return None, 0


def adoption_gate(baseline_scores, candidate_scores, min_samples=5, min_gain=0.05, min_trials=None):
    """候補を恒久的に採用してよいかを返す。

    baseline_scores / candidate_scores は試行ごとのスコア列、または
    {"mean": 平均, "n": 試行回数} の辞書。min_trials は min_samples の別名。
    戻り値は adopt（真偽）、decision（adopt / hold）、reason、平均、改善幅、試行回数。
    """
    if min_trials is not None:
        min_samples = min_trials
    base_mean, base_n = _summary(baseline_scores)
    cand_mean, cand_n = _summary(candidate_scores)
    result = {
        "adopt": False,
        "decision": "hold",
        "reason": "invalid evidence",
        "baseline_mean": base_mean,
        "candidate_mean": cand_mean,
        "gain": None,
        "baseline_n": base_n,
        "candidate_n": cand_n,
        "min_samples": min_samples,
        "min_gain": min_gain,
    }
    if base_mean is None or cand_mean is None:
        return result

    gain = cand_mean - base_mean
    result["gain"] = gain
    if base_n < min_samples or cand_n < min_samples:
        result["reason"] = "insufficient evidence"
    elif gain < 0:
        result["reason"] = "regression against baseline"
    elif gain < min_gain:
        result["reason"] = "improvement below threshold"
    else:
        result.update(adopt=True, decision="adopt", reason="improvement confirmed")
    return result
