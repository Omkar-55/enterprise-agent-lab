#!/usr/bin/env python3
"""A/B test readout: checks the experiment is valid, then says what it found.

  readout  - sample ratio mismatch (SRM) check, per-variant lift, confidence
             intervals and p-values for proportion and mean metrics (Holm
             correction when there are several treatments), guardrail checks,
             minimum detectable effect, and a decision: ship, don't ship,
             keep running, or invalid.
  plan     - users needed per arm to detect a given lift.

Standard library only (normal approximations; fine for the sample sizes of
product experiments, say n > 500 per arm).

Usage:
  readout.py readout experiment.json [--alpha 0.05] [--format json|md]
  readout.py plan --baseline 0.042 --relative-mde 0.05 [--alpha 0.05 --power 0.8 --arms 2]
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _messy as messy  # noqa: E402  shared readers, see agent_skills/shared/_messy.py

SRM_ALPHA = 0.001


def norm_cdf(x):
    return 0.5 * math.erfc(-x / math.sqrt(2))


def norm_ppf(p):
    """Inverse normal CDF (Acklam's approximation, |error| < 1e-9 after one Newton step)."""
    if not 0 < p < 1:
        raise ValueError("p must be in (0, 1)")
    a = [-3.969683028665376e+01, 2.209460984245205e+02, -2.759285104469687e+02, 1.383577518672690e+02, -3.066479806614716e+01, 2.506628277459239e+00]
    b = [-5.447609879822406e+01, 1.615858368580409e+02, -1.556989798598866e+02, 6.680131188771972e+01, -1.328068155288572e+01]
    c = [-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e+00, -2.549732539343734e+00, 4.374664141464968e+00, 2.938163982698783e+00]
    d = [7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e+00, 3.754408661907416e+00]
    pl = 0.02425
    if p < pl:
        q = math.sqrt(-2 * math.log(p))
        x = (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1)
    elif p > 1 - pl:
        q = math.sqrt(-2 * math.log(1 - p))
        x = -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1)
    else:
        q = p - 0.5
        r = q * q
        x = (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1)
    e = norm_cdf(x) - p
    return x - e * math.sqrt(2 * math.pi) * math.exp(x * x / 2)


def chi2_sf(x, k):
    """Survival function of chi-square with k degrees of freedom (series for the regularized gamma)."""
    if x <= 0:
        return 1.0
    s, a = k / 2.0, x / 2.0
    term = total = 1.0 / s
    n = 1
    while term > total * 1e-15 and n < 10000:
        term *= a / (s + n)
        total += term
        n += 1
    lower = total * math.exp(-a + s * math.log(a) - math.lgamma(s))
    return max(0.0, 1.0 - lower)


def srm(variants, expected):
    total = sum(v["users"] for v in variants.values())
    stat = sum((v["users"] - total * expected[k]) ** 2 / (total * expected[k]) for k, v in variants.items())
    p = chi2_sf(stat, len(variants) - 1)
    return {"chi2": round(stat, 3), "p_value": float(f"{p:.6g}"), "mismatch": p < SRM_ALPHA,
            "observed_share": {k: round(v["users"] / total, 4) for k, v in variants.items()}}


def compare(ctrl, trt, alpha):
    t = ctrl["type"]
    if t == "proportion":
        n1, n2 = ctrl.get("n"), trt.get("n")
        p1, p2 = ctrl["successes"] / n1, trt["successes"] / n2
        diff = p2 - p1
        pooled = (ctrl["successes"] + trt["successes"]) / (n1 + n2)
        se0 = math.sqrt(pooled * (1 - pooled) * (1 / n1 + 1 / n2))
        se = math.sqrt(p1 * (1 - p1) / n1 + p2 * (1 - p2) / n2)
        z = diff / se0 if se0 else 0.0
        base = p1
        mde_se = math.sqrt(2 * p1 * (1 - p1) / ((n1 + n2) / 2)) if p1 else None
        values = (p1, p2)
    elif t == "mean":
        n1, n2 = ctrl["n"], trt["n"]
        diff = trt["mean"] - ctrl["mean"]
        se = math.sqrt(ctrl["sd"] ** 2 / n1 + trt["sd"] ** 2 / n2)
        z = diff / se if se else 0.0
        base = ctrl["mean"]
        mde_se = math.sqrt(2 * ctrl["sd"] ** 2 / ((n1 + n2) / 2))
        values = (ctrl["mean"], trt["mean"])
    else:
        raise ValueError(f"unknown metric type {t!r}")
    zc = norm_ppf(1 - alpha / 2)
    p = 2 * (1 - norm_cdf(abs(z)))
    mde_abs = (zc + norm_ppf(0.8)) * mde_se if mde_se else None
    return {
        "control": round(values[0], 6), "treatment": round(values[1], 6),
        "abs_diff": round(diff, 6), "rel_lift": round(diff / base, 4) if base else None,
        "ci_abs": [round(diff - zc * se, 6), round(diff + zc * se, 6)],
        "ci_rel": [round((diff - zc * se) / base, 4), round((diff + zc * se) / base, 4)] if base else None,
        "z": round(z, 3), "p_value": float(f"{p:.6g}"),
        "mde_rel_80pct_power": round(mde_abs / base, 4) if mde_abs and base else None,
    }


def holm(pvals, alpha):
    """Return {key: significant?} with Holm-Bonferroni correction."""
    order = sorted(pvals.items(), key=lambda kv: kv[1])
    out, m, stop = {}, len(order), False
    for i, (k, p) in enumerate(order):
        sig = (not stop) and p <= alpha / (m - i)
        stop = stop or not sig
        out[k] = sig
    return out


DIRECTIONS = ("lower_is_better", "higher_is_better")


def normalise(exp):
    """An experiment file as people write it read the same: counts as text ("50,112"), arm names in another case
    (Control), an expected split in percent (50/50), directions written "lower is better". A split that adds up to
    neither 1 nor 100, or a direction that is neither, stops the run."""
    exp = json.loads(json.dumps(exp))
    split = exp.get("expected_split") or {}
    names = list(split) or [exp.get("control", "control")]
    variants = {}
    for k, v in exp["variants"].items():
        name = messy.match(k, names) or k
        if name in variants:
            raise ValueError(f"two arms are both {name!r}")
        v["users"] = messy.integer(v["users"], f"{k} users")
        for mk, m in v.get("metrics", {}).items():
            for f in ("successes", "n"):
                if f in m:
                    m[f] = messy.integer(m[f], f"{k} {mk} {f}")
            for f in ("mean", "sd"):
                if f in m:
                    m[f] = messy.amount(m[f], f"{k} {mk} {f}")
        variants[name] = v
    exp["variants"] = variants
    if exp.get("control"):
        exp["control"] = messy.match(exp["control"], variants) or exp["control"]
    if split:
        vals = {k: messy.percent(v, f"expected_split {k}") for k, v in split.items()}
        total = sum(vals.values())
        if abs(total - 100) < 0.5:
            vals = {k: v / 100 for k, v in vals.items()}
        elif abs(total - 1) > 0.005:
            raise ValueError(f"expected_split adds up to {total:g}; write shares that add up to 1 (or 100)")
        exp["expected_split"] = vals
    for g, rule in (exp.get("guardrails") or {}).items():
        d = messy.match(rule.get("direction"), DIRECTIONS)
        if d is None:
            raise ValueError(f"guardrail {g}: direction {rule.get('direction')!r}; use lower_is_better or higher_is_better")
        rule["direction"] = d
    return exp


def readout(exp, alpha=0.05):
    exp = normalise(exp)
    variants = exp["variants"]
    ctrl_name = exp.get("control", "control")
    treatments = [k for k in variants if k != ctrl_name]
    for v in variants.values():  # default n for proportion metrics = users
        for m in v["metrics"].values():
            m.setdefault("n", v["users"])
    s = srm(variants, exp["expected_split"])
    primary = exp["primary"]
    guard = exp.get("guardrails", {})
    results = {}
    for t in treatments:
        results[t] = {m: compare(variants[ctrl_name]["metrics"][m], variants[t]["metrics"][m], alpha)
                      for m in variants[ctrl_name]["metrics"]}
    sig = holm({t: results[t][primary]["p_value"] for t in treatments}, alpha)
    decisions = {}
    for t in treatments:
        r = results[t][primary]
        reasons = []
        harmed = []
        for g, rule in guard.items():
            gr = results[t].get(g)
            if not gr or gr["rel_lift"] is None:
                continue
            worse = gr["rel_lift"] > 0 if rule["direction"] == "lower_is_better" else gr["rel_lift"] < 0
            bad_bound = gr["ci_rel"][1] if rule["direction"] == "lower_is_better" else -gr["ci_rel"][0]
            if worse and gr["p_value"] < alpha and abs(gr["rel_lift"]) > rule["max_relative_harm"]:
                harmed.append(f"{g} {gr['rel_lift']:+.1%} (significant, limit {rule['max_relative_harm']:.0%})")
            elif bad_bound > rule["max_relative_harm"]:
                reasons.append(f"guardrail {g} not yet ruled out: could be up to {bad_bound:.1%} worse")
        if s["mismatch"]:
            decision = "invalid"
            reasons.insert(0, f"sample ratio mismatch (p={s['p_value']:.2g}); fix assignment before reading results")
        elif harmed:
            decision = "dont_ship"
            reasons.insert(0, "guardrail harmed: " + "; ".join(harmed))
        elif sig[t] and r["abs_diff"] > 0:
            decision = "ship" if not reasons else "ship_with_caution"
            reasons.insert(0, f"{primary} {r['rel_lift']:+.1%} (95% CI {r['ci_rel'][0]:+.1%} to {r['ci_rel'][1]:+.1%})")
        elif sig[t] and r["abs_diff"] < 0:
            decision = "dont_ship"
            reasons.insert(0, f"{primary} {r['rel_lift']:+.1%}, significantly worse")
        else:
            decision = "keep_running" if r["mde_rel_80pct_power"] and r["mde_rel_80pct_power"] > exp.get("target_rel_lift", 0.0) else "no_effect"
            reasons.insert(0, f"{primary} {r['rel_lift']:+.1%} not significant (p={r['p_value']:.2f}); "
                              f"this test can detect about {r['mde_rel_80pct_power']:.1%} at 80% power")
            tgt = exp.get("target_rel_lift")
            if decision == "keep_running" and tgt and variants[ctrl_name]["metrics"][primary]["type"] == "proportion":
                need = plan(r["control"], tgt, alpha, 0.8, len(variants))["users_per_arm"]
                have = variants[t]["users"]
                reasons.append(f"to detect {tgt:+.0%} needs about {need:,} users per arm (have {have:,})")
        decisions[t] = {"decision": decision, "primary_significant_after_correction": sig[t], "reasons": reasons}
    return {"name": exp.get("name"), "alpha": alpha, "srm": s, "results": results, "decisions": decisions}


def plan(baseline, rel_mde, alpha=0.05, power=0.8, arms=2):
    comparisons = max(1, arms - 1)
    a = alpha / comparisons
    p1, p2 = baseline, baseline * (1 + rel_mde)
    pbar = (p1 + p2) / 2
    za, zb = norm_ppf(1 - a / 2), norm_ppf(power)
    n = ((za * math.sqrt(2 * pbar * (1 - pbar)) + zb * math.sqrt(p1 * (1 - p1) + p2 * (1 - p2))) ** 2) / (p2 - p1) ** 2
    return {"baseline": baseline, "relative_mde": rel_mde, "alpha_per_comparison": round(a, 4), "power": power,
            "users_per_arm": math.ceil(n), "total_users": math.ceil(n) * arms}


def to_markdown(res):
    L = [f"# A/B readout: {res['name']}", "",
         f"**Sample ratio:** {'MISMATCH' if res['srm']['mismatch'] else 'ok'} (chi2 {res['srm']['chi2']}, p={res['srm']['p_value']:.3g}; shares {res['srm']['observed_share']})", ""]
    for t, d in res["decisions"].items():
        L += [f"## {t}: {d['decision'].replace('_', ' ').upper()}", ""] + [f"- {r}" for r in d["reasons"]] + [""]
        L += ["| Metric | Control | Treatment | Lift | 95% CI | p |", "|---|---|---|---|---|---|"]
        for m, r in res["results"][t].items():
            ci = f"{r['ci_rel'][0]:+.1%} to {r['ci_rel'][1]:+.1%}" if r["ci_rel"] else "n/a"
            L.append(f"| {m} | {r['control']:.4g} | {r['treatment']:.4g} | {r['rel_lift']:+.1%} | {ci} | {r['p_value']:.3g} |")
        L.append("")
    return "\n".join(L)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("readout")
    r.add_argument("experiment", type=Path)
    r.add_argument("--alpha", type=float, default=0.05)
    r.add_argument("--format", choices=["json", "md"], default="json")
    pl = sub.add_parser("plan")
    pl.add_argument("--baseline", type=float, required=True)
    pl.add_argument("--relative-mde", type=float, required=True)
    pl.add_argument("--alpha", type=float, default=0.05)
    pl.add_argument("--power", type=float, default=0.8)
    pl.add_argument("--arms", type=int, default=2)
    a = p.parse_args(argv)
    try:
        if a.cmd == "plan":
            print(json.dumps(plan(a.baseline, a.relative_mde, a.alpha, a.power, a.arms), indent=2))
            return 0
        res = readout(messy.read_json(a.experiment), a.alpha)
    except (KeyError, ValueError, FileNotFoundError, ZeroDivisionError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2) if a.format == "json" else to_markdown(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
