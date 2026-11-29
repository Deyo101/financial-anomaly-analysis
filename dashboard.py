import altair as alt
import pandas as pd
import streamlit as st

# Fixed hue order, not cycled -- same ratio gets the same color on every chart.
BLUE = "#2a78d6"
ORANGE = "#eb6834"
AQUA = "#1baf7a"

st.set_page_config(page_title="Financial Anomaly Dashboard", layout="wide")

ledger = pd.read_csv("peer_group.csv")

st.title("Financial Anomaly Dashboard")
st.caption(
    "DIF-inspired risk scoring for a large-cap tech peer group, built on SEC EDGAR filings."
)

companies = sorted(ledger["company"].unique())
selected = st.selectbox("Company", companies)
company_df = ledger[ledger["company"] == selected].sort_values("fiscal_year")

st.subheader(f"{selected} -- ratio history")
display_cols = [
    "fiscal_year", "net_profit_margin", "return_on_assets", "return_on_equity",
    "debt_to_equity", "current_ratio", "revenue_growth",
]
st.dataframe(
    company_df[display_cols].style.format({
        "net_profit_margin": "{:.1%}",
        "return_on_assets": "{:.1%}",
        "return_on_equity": "{:.1%}",
        "debt_to_equity": "{:.2f}x",
        "current_ratio": "{:.2f}x",
        "revenue_growth": "{:.1%}",
    }, na_rep="--"),
    hide_index=True,
    use_container_width=True,
)

left, right = st.columns(2)

with left:
    st.subheader("Profitability & returns")
    profitability = company_df.melt(
        id_vars="fiscal_year",
        value_vars=["net_profit_margin", "return_on_assets", "return_on_equity"],
        var_name="ratio", value_name="value",
    )
    st.altair_chart(
        alt.Chart(profitability).mark_line(point=True).encode(
            x=alt.X("fiscal_year:O", title="Fiscal year"),
            y=alt.Y("value:Q", title="Ratio", axis=alt.Axis(format="%")),
            color=alt.Color(
                "ratio:N", title="Ratio",
                scale=alt.Scale(
                    domain=["net_profit_margin", "return_on_assets", "return_on_equity"],
                    range=[BLUE, ORANGE, AQUA],
                ),
            ),
            tooltip=["fiscal_year", "ratio", alt.Tooltip("value:Q", format=".1%")],
        ),
        use_container_width=True,
    )

with right:
    st.subheader("Leverage & liquidity")
    leverage = company_df.melt(
        id_vars="fiscal_year",
        value_vars=["debt_to_equity", "current_ratio"],
        var_name="ratio", value_name="value",
    )
    st.altair_chart(
        alt.Chart(leverage).mark_line(point=True).encode(
            x=alt.X("fiscal_year:O", title="Fiscal year"),
            y=alt.Y("value:Q", title="Ratio (x)"),
            color=alt.Color(
                "ratio:N", title="Ratio",
                scale=alt.Scale(domain=["debt_to_equity", "current_ratio"], range=[BLUE, ORANGE]),
            ),
            tooltip=["fiscal_year", "ratio", alt.Tooltip("value:Q", format=".2f")],
        ),
        use_container_width=True,
    )

st.subheader("Risk leaderboard -- all companies, all years")
leaderboard = ledger.sort_values(["fiscal_year", "risk_rank"])[
    ["fiscal_year", "company", "risk_score", "risk_rank"]
].copy()
leaderboard["flag"] = leaderboard["risk_rank"].apply(lambda r: "⚠ Highest risk" if r == 1 else "")
leaderboard.columns = ["Fiscal Year", "Company", "Risk Score", "Rank", "Flag"]

st.dataframe(
    leaderboard,
    hide_index=True,
    use_container_width=True,
    column_config={
        "Risk Score": st.column_config.ProgressColumn(
            "Risk Score", format="%.2f", min_value=0,
            max_value=float(ledger["risk_score"].max()),
        ),
    },
)
