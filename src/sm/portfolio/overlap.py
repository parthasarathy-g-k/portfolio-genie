"""Fund overlap from imported stock-level holdings.

Overlap(A,B) = sum of min(weight_A, weight_B) across stocks. 60% means the two
funds share 60% of their portfolios.
"""

from __future__ import annotations

from ..db import query


def build() -> dict:
    frame = query("SELECT scheme_code, stock_symbol, weight, as_of FROM fund_holdings")
    if frame.is_empty():
        return {"pairs": [], "effective_stocks": None, "stocks": 0, "funds": 0}

    df = frame.to_pandas()
    df["weight"] = df["weight"].astype(float)
    # Weights may be percentages or fractions; normalise per fund.
    df["weight"] = df.groupby("scheme_code")["weight"].transform(
        lambda values: values / values.sum() if values.sum() else values
    )
    pivot = df.pivot_table(
        index="scheme_code", columns="stock_symbol", values="weight", aggfunc="sum"
    ).fillna(0.0)

    schemes = list(pivot.index)
    pairs = []
    for i, left in enumerate(schemes):
        for right in schemes[i + 1 :]:
            overlap = float(
                sum(min(pivot.loc[left, stock], pivot.loc[right, stock]) for stock in pivot.columns)
            )
            pairs.append({"left": left, "right": right, "overlap": overlap})

    average = pivot.mean(axis=0)
    hhi = float((average**2).sum())
    names = (
        dict(query("SELECT scheme_code, scheme_name FROM mf_positions").iter_rows())
        if not query("SELECT count(*) FROM mf_positions").is_empty()
        else {}
    )
    for pair in pairs:
        pair["left_name"] = names.get(pair["left"], pair["left"])
        pair["right_name"] = names.get(pair["right"], pair["right"])

    return {
        "pairs": sorted(pairs, key=lambda item: item["overlap"], reverse=True),
        "effective_stocks": (1.0 / hhi) if hhi else None,
        "stocks": pivot.shape[1],
        "funds": pivot.shape[0],
    }
