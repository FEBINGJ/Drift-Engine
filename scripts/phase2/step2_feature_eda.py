"""Step 2 - look at the features: 4 charts, a per-feature table and a short report in outputs/phase2/.

    python scripts/phase2/step2_feature_eda.py [--warmup 30]

Days before --warmup (days since the user's first event) are left out of the comparisons, because "first time seen"
features are inflated while a user is new. Only days when the user was active are compared.
"""
import argparse
import json
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from _common import fail, paths  # noqa: E402
from engine.features.catalog import BEHAVIOUR_FEATURES, FEATURE_GROUP, HOUR_FEATURES  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None)
    ap.add_argument("--warmup", type=int, default=30)
    a = ap.parse_args()
    p = paths(a.root)
    if not (os.path.isfile(p["features"]) and os.path.isfile(p["labels"])):
        fail("feature files not found. Run step1_build_features.py first.")
    f = pd.read_csv(p["features"])
    lab = pd.read_csv(p["labels"])
    d = f.merge(lab[["org_id", "user_id", "date", "is_insider", "in_window"]], on=["org_id", "user_id", "date"], how="left")
    os.makedirs(p["out"], exist_ok=True)
    span_days = int(d["user_day_index"].max()) + 1
    if span_days <= a.warmup + 5:
        print(f"NOTE: the data covers only {span_days} days per user, so a {a.warmup}-day warm-up leaves almost nothing to compare. "
              f"Use a smaller --warmup (for example {max(span_days // 5, 1)}).")

    act = d[(d["active"] == 1) & (d["user_day_index"] >= a.warmup)]
    normal = act[act["is_insider"] == 0]
    inwin = act[act["in_window"] == 1]
    insider_out = act[(act["is_insider"] == 1) & (act["in_window"] == 0)]
    feats = [c for c in BEHAVIOUR_FEATURES if c not in HOUR_FEATURES]

    # ------------------------------------------------ per-feature table
    eps = 0.01
    rows = []
    for c in BEHAVIOUR_FEATURES:
        rows.append({
            "feature": c, "group": FEATURE_GROUP[c],
            "pct_active_days_nonzero": float((act[c].fillna(0) != 0).mean() * 100) if len(act) else np.nan,
            "mean_normal": float(normal[c].mean()) if len(normal) else np.nan,
            "mean_insider_outside_window": float(insider_out[c].mean()) if len(insider_out) else np.nan,
            "mean_insider_in_window": float(inwin[c].mean()) if len(inwin) else np.nan,
        })
    st = pd.DataFrame(rows)
    st["window_vs_normal_ratio"] = (st["mean_insider_in_window"] + eps) / (st["mean_normal"] + eps)
    st.to_csv(os.path.join(p["out"], "feature_stats.csv"), index=False)

    # ------------------------------------------------ chart 1: how often is each feature non-zero
    s1 = st[~st["feature"].isin(HOUR_FEATURES)].sort_values("pct_active_days_nonzero")
    fig, ax = plt.subplots(figsize=(8, 8))
    ax.barh(s1["feature"], s1["pct_active_days_nonzero"], color="#2f6fdb")
    ax.set_xlabel("% of active user-days where the feature is not zero")
    ax.set_title("How often does each feature fire?")
    fig.tight_layout()
    fig.savefig(os.path.join(p["out"], "1_feature_sparsity.png"), dpi=130)
    plt.close(fig)

    # ------------------------------------------------ chart 2: which features separate insiders in their window
    s2 = st[(st["pct_active_days_nonzero"] > 0.5) & ~st["feature"].isin(HOUR_FEATURES)].dropna(
        subset=["window_vs_normal_ratio"]).copy()
    s2["log2"] = np.log2(s2["window_vs_normal_ratio"])
    s2 = s2.sort_values("log2")
    fig, ax = plt.subplots(figsize=(8, 8))
    ax.barh(s2["feature"], s2["log2"], color=np.where(s2["log2"] >= 0, "#d6453d", "#2f6fdb"))
    ax.axvline(0, color="#333", lw=1)
    ax.set_xlabel("log2(insider in window / normal user), per active day. +1 = twice as high")
    ax.set_title("Which features move when an insider turns malicious?")
    fig.tight_layout()
    fig.savefig(os.path.join(p["out"], "2_insider_vs_normal.png"), dpi=130)
    plt.close(fig)

    # ------------------------------------------------ chart 3: week profile
    wk = d.groupby("dow")[["total_events", "logon_count", "web_count"]].mean().reindex(range(7))
    fig, ax = plt.subplots(figsize=(8, 4))
    ax.bar(range(7), wk["total_events"], color="#2f6fdb")
    ax.set_xticks(range(7))
    ax.set_xticklabels(["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"])
    ax.set_ylabel("average events per user-day")
    ax.set_title("Weekly rhythm (all days, inactive days count as zero)")
    fig.tight_layout()
    fig.savefig(os.path.join(p["out"], "3_week_profile.png"), dpi=130)
    plt.close(fig)

    # ------------------------------------------------ chart 4: correlation
    use = [c for c in feats if act[c].std() > 0]
    corr = act[use].corr(method="spearman") if len(act) > 2 and len(use) > 1 else pd.DataFrame()
    fig, ax = plt.subplots(figsize=(9, 8))
    if len(corr):
        im = ax.imshow(corr.values, cmap="RdBu_r", vmin=-1, vmax=1)
        ax.set_xticks(range(len(use)))
        ax.set_yticks(range(len(use)))
        ax.set_xticklabels(use, rotation=90, fontsize=7)
        ax.set_yticklabels(use, fontsize=7)
        fig.colorbar(im, ax=ax, fraction=0.04)
    ax.set_title("How much do the features overlap? (Spearman correlation, active days)")
    fig.tight_layout()
    fig.savefig(os.path.join(p["out"], "4_correlation.png"), dpi=130)
    plt.close(fig)

    # ------------------------------------------------ report
    never = st.loc[st["pct_active_days_nonzero"].fillna(0) == 0, "feature"].tolist()
    top = s2.sort_values("log2", ascending=False).head(5)
    pairs = []
    if len(corr):
        m = corr.where(np.triu(np.ones(corr.shape), 1).astype(bool)).stack()
        pairs = [(i, j, v) for (i, j), v in m[m.abs() > 0.95].items()]
    ins_days = len(inwin)
    lines = ["# Phase 2 feature report", "",
             f"- User-days: {len(d):,}; active: {int(d['active'].sum()):,}; compared after a {a.warmup}-day warm-up: {len(act):,}",
             f"- Insider days inside their window (after warm-up): {ins_days:,}; normal-user days: {len(normal):,}",
             f"- Features that never fire on the chosen users: {never if never else 'none'}" if len(act) else
             "- Nothing left to compare after the warm-up: use a smaller --warmup",
             "- Top features by insider-window vs normal (ratio on average per active day): " +
             (", ".join(f"{r.feature} x{2 ** r.log2:.1f}" for r in top.itertuples()) if len(top) else "n/a"),
             f"- Nearly duplicate feature pairs (|Spearman| > 0.95): {[(i, j, round(v, 2)) for i, j, v in pairs] if pairs else 'none'}",
             "", "Charts: 1_feature_sparsity.png, 2_insider_vs_normal.png, 3_week_profile.png, 4_correlation.png",
             "Table: feature_stats.csv"]
    with open(os.path.join(p["out"], "feature_report.md"), "w") as fh:
        fh.write("\n".join(lines) + "\n")
    with open(os.path.join(p["out"], "feature_eda_summary.json"), "w") as fh:
        json.dump({"user_days": int(len(d)), "compared_days": int(len(act)), "insider_window_days": int(ins_days),
                   "never_fire": never, "top_separating": top["feature"].tolist(), "warmup": a.warmup}, fh, indent=2)
    print("\n".join(lines))
    print(f"\nWrote files to {p['out']}")


if __name__ == "__main__":
    main()
