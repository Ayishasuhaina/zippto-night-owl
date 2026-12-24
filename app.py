"""Zippto Night Owl — Interactive Profitability & Experimentation Dashboard."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from scipy import stats

st.set_page_config(
    page_title="Zippto Night Owl — Analytics Dashboard",
    page_icon="🦉",
    layout="wide",
    initial_sidebar_state="expanded",
)

PROC_DIR = Path(__file__).resolve().parent / "data" / "processed"
START_DATE = pd.Timestamp("2026-08-03 00:00:00")
LAUNCH_DATE = pd.Timestamp("2026-09-28 00:00:00")


@st.cache_data
def load_data() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame, dict]:
    """Load validated processed datasets from data/processed/."""
    orders = pd.read_csv(PROC_DIR / "orders_delivered.csv", low_memory=False)
    customers = pd.read_csv(PROC_DIR / "customers.csv", low_memory=False)
    stores = pd.read_csv(PROC_DIR / "stores.csv", low_memory=False)
    exp = pd.read_csv(PROC_DIR / "experiment_assignment.csv", low_memory=False)
    cost_sheet = json.loads((PROC_DIR / "cost_sheet.json").read_text(encoding="utf-8"))

    orders["created_at_ist"] = pd.to_datetime(orders["created_at_ist"])
    orders["week_num"] = ((orders["created_at_ist"] - START_DATE).dt.days // 7) + 1
    orders["day_part"] = np.where(orders["is_night"], "Night (00:00–03:59)", "Day (04:00–23:59)")
    orders["var_cm"] = (
        orders["net_revenue"] - orders["rider_cost_per_order"] - orders["packaging_cost"]
    )
    orders = orders.merge(exp[["customer_id", "experiment_group"]], on="customer_id", how="left")
    return orders, customers, stores, exp, cost_sheet


def two_sample_stats(a: pd.Series, b: pd.Series) -> dict[str, float]:
    """Compute Welch's t-test p-value, difference, 95% CI, and % lift."""
    m1, m2 = float(a.mean()), float(b.mean())
    se = float(np.sqrt(a.var(ddof=1) / len(a) + b.var(ddof=1) / len(b)))
    diff = m1 - m2
    ci_lo, ci_hi = diff - 1.96 * se, diff + 1.96 * se
    _, pval = stats.ttest_ind(a, b, equal_var=False)
    lift = 100.0 * diff / m2 if m2 != 0 else np.nan
    lift_lo = 100.0 * ci_lo / m2 if m2 != 0 else np.nan
    lift_hi = 100.0 * ci_hi / m2 if m2 != 0 else np.nan
    return {
        "treat": m1,
        "ctrl": m2,
        "diff": diff,
        "ci_lo": ci_lo,
        "ci_hi": ci_hi,
        "lift_pct": lift,
        "lift_ci_lo": lift_lo,
        "lift_ci_hi": lift_hi,
        "p_value": float(pval),
    }


def compute_fixed_night_cost(
    df_filtered: pd.DataFrame,
    stores: pd.DataFrame,
    selected_cities: list[str],
    hour_band: str,
    week_range: tuple[int, int],
    night_store_cost_rate: float,
) -> float:
    """Allocate fixed night store cost (INR 2,300/night-enabled store/night) for launch weeks."""
    if hour_band == "Day (04:00–23:59)":
        return 0.0
    launch_weeks_selected = [w for w in range(max(9, week_range[0]), week_range[1] + 1)]
    if not launch_weeks_selected:
        return 0.0
    n_nights = len(launch_weeks_selected) * 7
    n_night_stores = int(
        stores.loc[(stores["night_enabled"]) & (stores["city"].isin(selected_cities)), "store_id"].nunique()
    )
    return float(n_night_stores * n_nights * night_store_cost_rate)


def main() -> None:
    orders, customers, stores, exp, cost_sheet = load_data()
    night_store_rate = float(cost_sheet["night_store_cost_per_store_per_night_inr"])

    st.title("🦉 Zippto Night Owl — Profitability & Experiment Dashboard")
    st.caption(
        "Validated delivered-order analytics (16 weeks: 3 Aug – 22 Nov 2026 IST; "
        "Night Owl launched Week 9 on 28 Sep 2026)."
    )

    # -------------------------------------------------------------------------
    # Sidebar Interactive Filters
    # -------------------------------------------------------------------------
    st.sidebar.header("Filters")
    all_cities = sorted(orders["city"].unique().tolist())
    selected_cities = st.sidebar.multiselect("City", all_cities, default=all_cities)
    if not selected_cities:
        selected_cities = all_cities

    hour_band = st.sidebar.radio(
        "Hour Band",
        ["All Hours", "Night (00:00–03:59)", "Day (04:00–23:59)"],
        index=0,
    )

    launch_preset = st.sidebar.checkbox("Since Launch Only (Weeks 9–16)", value=True)
    if launch_preset:
        week_range = st.sidebar.slider("Week Range", 1, 16, (9, 16))
    else:
        week_range = st.sidebar.slider("Week Range", 1, 16, (1, 16))

    exp_options = ["All", "free_delivery", "control"]
    selected_exp = st.sidebar.selectbox("Experiment Group", exp_options, index=0)

    # Apply filters
    mask = (
        orders["city"].isin(selected_cities)
        & orders["week_num"].between(week_range[0], week_range[1])
    )
    if hour_band == "Night (00:00–03:59)":
        mask &= orders["is_night"]
    elif hour_band == "Day (04:00–23:59)":
        mask &= ~orders["is_night"]

    if selected_exp != "All":
        mask &= orders["experiment_group"] == selected_exp

    df_f = orders.loc[mask].copy()

    if df_f.empty:
        st.warning("No orders match the current filter selection.")
        return

    # -------------------------------------------------------------------------
    # Top KPI Cards
    # -------------------------------------------------------------------------
    total_orders = len(df_f)
    net_gmv = float(df_f["net_gmv"].sum())
    aov = float(df_f["gmv"].mean())
    fixed_night_cost = compute_fixed_night_cost(
        df_f, stores, selected_cities, hour_band, week_range, night_store_rate
    )
    # Scale fixed store cost only if filtering to a single experiment arm (~50% share)
    if selected_exp != "All":
        exp_share = float((exp["experiment_group"] == selected_exp).mean())
        fixed_night_cost_eff = fixed_night_cost * exp_share
        cm_help = "Includes proportional share of fixed night store cost for selected experiment arm."
    else:
        fixed_night_cost_eff = fixed_night_cost
        cm_help = "Net revenue minus rider cost, packaging cost (₹7), and fixed night store cost (₹2,300/night-enabled store/night for Weeks 9–16)."

    total_cm = float(df_f["var_cm"].sum()) - fixed_night_cost_eff
    cm_per_order = total_cm / total_orders

    cust_counts = df_f.groupby("customer_id")["order_id"].nunique()
    repeat_rate = 100.0 * float((cust_counts >= 2).mean())

    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric("Total Delivered Orders", f"{total_orders:,}")
    k2.metric("Net GMV", f"₹{net_gmv:,.0f}")
    k3.metric("Average Order Value", f"₹{aov:,.2f}")
    k4.metric("Contribution Margin / Order", f"₹{cm_per_order:,.2f}", help=cm_help)
    k5.metric(
        "Repeat Customer Rate",
        f"{repeat_rate:.2f}%",
        help="% of active customers in the filtered slice with >= 2 delivered orders.",
    )

    # -------------------------------------------------------------------------
    # Tabs
    # -------------------------------------------------------------------------
    tab1, tab2, tab3, tab4 = st.tabs(
        [
            "📊 Profitability & City Economics",
            "📈 Trends, SLA & Refunds",
            "🧪 Free-Delivery Experiment",
            "🔍 Drill-Down Tables",
        ]
    )

    # =========================================================================
    # TAB 1: Profitability & City Economics
    # =========================================================================
    with tab1:
        c1, c2 = st.columns(2)

        with c1:
            st.subheader("Night vs. Day Profitability")
            dp_rows = []
            for dp, g in df_f.groupby("day_part"):
                is_n = dp.startswith("Night")
                f_cost = fixed_night_cost_eff if is_n else 0.0
                cm_tot = float(g["var_cm"].sum()) - f_cost
                dp_rows.append(
                    {
                        "Day Part": dp,
                        "Orders": len(g),
                        "Net Revenue (₹)": float(g["net_revenue"].sum()),
                        "Variable Costs (₹)": float(g["rider_cost_per_order"].sum() + g["packaging_cost"].sum()),
                        "Fixed Night Store Cost (₹)": f_cost,
                        "CM / Order (₹)": cm_tot / len(g),
                    }
                )
            dp_df = pd.DataFrame(dp_rows)
            fig_dp = px.bar(
                dp_df,
                x="Day Part",
                y="CM / Order (₹)",
                color="Day Part",
                text=dp_df["CM / Order (₹)"].map(lambda v: f"₹{v:,.2f}"),
                title="Contribution Margin per Order: Night vs. Day",
                color_discrete_map={
                    "Night (00:00–03:59)": "#1f3b73",
                    "Day (04:00–23:59)": "#2ca02c",
                },
            )
            fig_dp.update_traces(textposition="outside")
            fig_dp.update_layout(showlegend=False, yaxis_title="Contribution Margin / Order (₹)")
            st.plotly_chart(fig_dp, width="stretch")

        with c2:
            st.subheader("City-Wise Contribution Margin per Order")
            city_rows = []
            for city_name, g in df_f.groupby("city"):
                c_fixed = compute_fixed_night_cost(
                    g, stores, [city_name], hour_band, week_range, night_store_rate
                )
                if selected_exp != "All":
                    c_fixed *= float((exp["experiment_group"] == selected_exp).mean())
                c_cm = float(g["var_cm"].sum()) - c_fixed
                city_rows.append(
                    {
                        "City": city_name,
                        "Orders": len(g),
                        "Net GMV (₹)": float(g["net_gmv"].sum()),
                        "Total CM (₹)": c_cm,
                        "CM / Order (₹)": c_cm / len(g),
                    }
                )
            city_df = pd.DataFrame(city_rows).sort_values("CM / Order (₹)")
            fig_city = px.bar(
                city_df,
                x="City",
                y="CM / Order (₹)",
                color="CM / Order (₹)",
                color_continuous_scale="RdYlGn",
                text=city_df["CM / Order (₹)"].map(lambda v: f"₹{v:,.2f}"),
                title="Contribution Margin per Order by City",
            )
            fig_city.update_traces(textposition="outside")
            fig_city.update_layout(yaxis_title="Contribution Margin / Order (₹)")
            st.plotly_chart(fig_city, width="stretch")

        st.subheader("Hourly Order Distribution (IST)")
        hr_df = (
            df_f.groupby(["ist_hour", "day_part"], as_index=False)
            .agg(Orders=("order_id", "count"), Net_GMV=("net_gmv", "sum"))
            .sort_values("ist_hour")
        )
        fig_hr = px.bar(
            hr_df,
            x="ist_hour",
            y="Orders",
            color="day_part",
            hover_data={"Net_GMV": ":,.0f"},
            title="Delivered Orders by Hour of Day (IST)",
            labels={"ist_hour": "Hour of Day (IST)", "Orders": "Delivered Orders", "day_part": "Period"},
            color_discrete_map={
                "Night (00:00–03:59)": "#1f3b73",
                "Day (04:00–23:59)": "#4c78a8",
            },
        )
        fig_hr.update_xaxes(dtick=1)
        st.plotly_chart(fig_hr, width="stretch")

    # =========================================================================
    # TAB 2: Trends, SLA & Refunds
    # =========================================================================
    with tab2:
        st.subheader("Weekly Order & Net GMV Trends (Weeks 1–16)")
        wk_df = (
            df_f.groupby(["week_num", "day_part"], as_index=False)
            .agg(Orders=("order_id", "count"), Net_GMV=("net_gmv", "sum"))
            .sort_values("week_num")
        )
        fig_wk = px.line(
            wk_df,
            x="week_num",
            y="Orders",
            color="day_part",
            markers=True,
            hover_data={"Net_GMV": ":,.0f"},
            title="Weekly Delivered Orders by Day Part (Night Owl Launched Week 9)",
            labels={"week_num": "Week Number", "Orders": "Delivered Orders", "day_part": "Period"},
        )
        fig_wk.add_vline(x=9, line_dash="dash", line_color="red", annotation_text="Week 9 Launch")
        fig_wk.update_xaxes(dtick=1)
        st.plotly_chart(fig_wk, width="stretch")

        s1, s2 = st.columns(2)
        with s1:
            st.subheader("On-Time Delivery Performance (%)")
            sla_df = (
                df_f.groupby(["city", "day_part"], as_index=False)
                .agg(
                    Orders=("order_id", "count"),
                    On_Time_Pct=("is_on_time", lambda x: 100.0 * x.mean()),
                )
            )
            fig_sla = px.bar(
                sla_df,
                x="city",
                y="On_Time_Pct",
                color="day_part",
                barmode="group",
                text=sla_df["On_Time_Pct"].map(lambda v: f"{v:.1f}%"),
                title="On-Time Delivery % (Delivered <= Promised Minutes)",
                labels={"city": "City", "On_Time_Pct": "On-Time %", "day_part": "Period"},
            )
            fig_sla.update_traces(textposition="outside")
            fig_sla.update_yaxes(range=[0, 100])
            st.plotly_chart(fig_sla, width="stretch")

        with s2:
            st.subheader("Refund Analysis (Refunded GMV % of Gross GMV)")
            ref_df = (
                df_f.groupby(["city", "day_part"], as_index=False)
                .agg(
                    Gross_GMV=("gmv", "sum"),
                    Refunded_GMV=("refunded_gmv", lambda x: abs(x.sum())),
                )
            )
            ref_df["Refund_Rate_Pct"] = 100.0 * ref_df["Refunded_GMV"] / ref_df["Gross_GMV"]
            fig_ref = px.bar(
                ref_df,
                x="city",
                y="Refund_Rate_Pct",
                color="day_part",
                barmode="group",
                text=ref_df["Refund_Rate_Pct"].map(lambda v: f"{v:.2f}%"),
                title="Refund Rate % by City & Day Part",
                labels={"city": "City", "Refund_Rate_Pct": "Refund Rate (%)", "day_part": "Period"},
            )
            fig_ref.update_traces(textposition="outside")
            st.plotly_chart(fig_ref, width="stretch")

    # =========================================================================
    # TAB 3: Free-Delivery Experiment Analysis
    # =========================================================================
    with tab3:
        st.subheader("Free-Delivery Experiment Analysis (Weeks 9–16, Since Launch)")

        # Build user-level frame across all assigned users in selected cities
        users_f = customers[customers["city"].isin(selected_cities)].merge(
            exp, on="customer_id", how="inner"
        )
        pre_u = (
            orders[(~orders["is_since_launch"]) & (orders["city"].isin(selected_cities))]
            .groupby("customer_id")
            .size()
            .rename("pre_orders")
            .reset_index()
        )
        pn_df = orders[
            orders["is_since_launch"] & orders["is_night"] & orders["city"].isin(selected_cities)
        ]
        pd_df = orders[
            orders["is_since_launch"] & (~orders["is_night"]) & orders["city"].isin(selected_cities)
        ]

        pn_u = pn_df.groupby("customer_id").agg(
            night_orders=("order_id", "count"),
            night_gmv=("gmv", "sum"),
            night_var_cm=("var_cm", "sum"),
        ).reset_index()
        pd_u = pd_df.groupby("customer_id").agg(
            day_orders=("order_id", "count"),
            day_gmv=("gmv", "sum"),
        ).reset_index()

        users_f = (
            users_f.merge(pre_u, on="customer_id", how="left")
            .merge(pn_u, on="customer_id", how="left")
            .merge(pd_u, on="customer_id", how="left")
            .fillna({"pre_orders": 0, "night_orders": 0, "night_gmv": 0.0, "night_var_cm": 0.0, "day_orders": 0, "day_gmv": 0.0})
        )
        users_f["night_converted"] = (users_f["night_orders"] > 0).astype(int)
        users_f["day_converted"] = (users_f["day_orders"] > 0).astype(int)

        t_u = users_f[users_f["experiment_group"] == "free_delivery"]
        c_u = users_f[users_f["experiment_group"] == "control"]

        # 1. Randomisation Balance
        st.markdown("#### 1. Randomisation Balance Checks")
        srm_p = float(stats.binomtest(len(t_u), len(t_u) + len(c_u), p=0.5).pvalue)
        city_ct = pd.crosstab(users_f["experiment_group"], users_f["city"])
        _, p_city, _, _ = stats.chi2_contingency(city_ct) if city_ct.shape[1] > 1 else (0, 1.0, 0, None)
        pre_res = two_sample_stats(t_u["pre_orders"], c_u["pre_orders"])

        b1, b2, b3 = st.columns(3)
        b1.metric("Sample Split (Free Delivery vs Control)", f"{len(t_u):,} vs {len(c_u):,}", f"SRM p = {srm_p:.4f}")
        b2.metric("City Balance (Chi-Square)", "Balanced" if p_city > 0.05 else "Imbalanced", f"p = {p_city:.4f}")
        b3.metric(
            "Pre-Launch Orders / User (Wks 1–8)",
            f"{pre_res['treat']:.4f} vs {pre_res['ctrl']:.4f}",
            f"p = {pre_res['p_value']:.4f}",
        )

        # 2. Core Experiment Metrics & Statistical Significance
        st.markdown("#### 2. Treatment vs. Control Metrics (95% CI & Welch's t-test)")
        pn_t = pn_df[pn_df["experiment_group"] == "free_delivery"]
        pn_c = pn_df[pn_df["experiment_group"] == "control"]
        pd_t = pd_df[pd_df["experiment_group"] == "free_delivery"]
        pd_c = pd_df[pd_df["experiment_group"] == "control"]

        stat_rows = []
        for name, a_s, b_s, fmt in [
            ("Night Conversion Rate", t_u["night_converted"], c_u["night_converted"], "pct"),
            ("Night Orders / Assigned User", t_u["night_orders"], c_u["night_orders"], "dec"),
            ("Night Variable CM / Assigned User (₹)", t_u["night_var_cm"], c_u["night_var_cm"], "inr"),
            ("Night AOV (₹)", pn_t["gmv"], pn_c["gmv"], "inr"),
            ("Night Variable CM / Order (₹)", pn_t["var_cm"], pn_c["var_cm"], "inr"),
            ("Day Conversion Rate (Spillover Check)", t_u["day_converted"], c_u["day_converted"], "pct"),
            ("Day Orders / Assigned User (Spillover Check)", t_u["day_orders"], c_u["day_orders"], "dec"),
            ("Day AOV (₹) (Spillover Check)", pd_t["gmv"], pd_c["gmv"], "inr"),
        ]:
            r = two_sample_stats(a_s, b_s)
            if fmt == "pct":
                t_str, c_str = f"{100*r['treat']:.2f}%", f"{100*r['ctrl']:.2f}%"
            elif fmt == "inr":
                t_str, c_str = f"₹{r['treat']:.2f}", f"₹{r['ctrl']:.2f}"
            else:
                t_str, c_str = f"{r['treat']:.4f}", f"{r['ctrl']:.4f}"
            stat_rows.append(
                {
                    "Metric": name,
                    "Free Delivery": t_str,
                    "Control": c_str,
                    "% Lift": f"{r['lift_pct']:+.2f}%",
                    "95% CI on % Lift": f"[{r['lift_ci_lo']:+.2f}%, {r['lift_ci_hi']:+.2f}%]",
                    "p-value": f"{r['p_value']:.4g}",
                    "Significant (α=0.05)": "Yes" if r["p_value"] < 0.05 else "No",
                }
            )
        st.dataframe(pd.DataFrame(stat_rows), width="stretch", hide_index=True)

        # 3. Novelty Effect Across Weeks 9-16
        st.markdown("#### 3. Novelty Effect Across Launch Weeks (Weeks 9–16)")
        wk_exp = (
            pn_df.groupby(["week_num", "experiment_group"], as_index=False)
            .agg(orders=("order_id", "count"))
        )
        grp_sizes = {"free_delivery": len(t_u), "control": len(c_u)}
        wk_exp["orders_per_user"] = wk_exp.apply(
            lambda x: x["orders"] / grp_sizes[x["experiment_group"]], axis=1
        )
        piv_exp = wk_exp.pivot(index="week_num", columns="experiment_group", values="orders_per_user").reset_index()
        piv_exp["lift_pct"] = 100.0 * (piv_exp["free_delivery"] - piv_exp["control"]) / piv_exp["control"]

        n1, n2 = st.columns(2)
        with n1:
            fig_nov = px.line(
                wk_exp,
                x="week_num",
                y="orders_per_user",
                color="experiment_group",
                markers=True,
                title="Weekly Night Orders per Assigned User",
                labels={"week_num": "Launch Week", "orders_per_user": "Night Orders / User", "experiment_group": "Group"},
            )
            fig_nov.update_xaxes(dtick=1)
            st.plotly_chart(fig_nov, width="stretch")
        with n2:
            fig_lift = px.bar(
                piv_exp,
                x="week_num",
                y="lift_pct",
                text=piv_exp["lift_pct"].map(lambda v: f"{v:+.1f}%"),
                title="Weekly % Lift in Night Orders / User (Novelty Decay)",
                labels={"week_num": "Launch Week", "lift_pct": "% Lift vs Control"},
            )
            fig_lift.update_traces(textposition="outside")
            fig_lift.add_hline(y=0, line_color="black", line_width=1)
            fig_lift.update_xaxes(dtick=1)
            st.plotly_chart(fig_lift, width="stretch")

        st.info(
            "**Limitations & Causal Guardrails:** "
            "(1) Fixed night store operating costs (₹2,300/store/night) are incurred at the store-night level and cannot be causally attributed to individual users; therefore, user-level profitability uses *variable* CM (`net_revenue - rider_cost - packaging_cost`). "
            "(2) The +14.85% overall lift exhibits severe novelty decay (+36.6% in Week 9 down to -0.03% in Week 16), so extrapolating the 8-week average lift as a permanent steady-state effect is unsupported. "
            "(3) Free delivery did not increase unique night buyer conversion (+1.67%, p=0.377) or AOV (+0.21%, p=0.707) and reduced variable CM per user by 30.96% (p < 1e-47)."
        )

    # =========================================================================
    # TAB 4: Drill-Down Tables
    # =========================================================================
    with tab4:
        st.subheader("City × Day Part Summary")
        drill_summary = (
            df_f.groupby(["city", "day_part"], as_index=False)
            .agg(
                Delivered_Orders=("order_id", "count"),
                Unique_Customers=("customer_id", "nunique"),
                Gross_GMV=("gmv", "sum"),
                Refunded_GMV=("refunded_gmv", "sum"),
                Net_GMV=("net_gmv", "sum"),
                Avg_AOV=("gmv", "mean"),
                On_Time_Pct=("is_on_time", lambda x: 100.0 * x.mean()),
                Variable_CM=("var_cm", "sum"),
            )
        )
        st.dataframe(drill_summary, width="stretch", hide_index=True)

        st.subheader("Sample Filtered Orders (Top 200)")
        sample_cols = [
            "order_id", "customer_id", "city", "created_at_ist", "day_part",
            "experiment_group", "gmv", "discount", "delivery_fee", "refunded_gmv",
            "net_gmv", "promised_minutes", "delivered_minutes", "is_on_time", "var_cm",
        ]
        st.dataframe(df_f[sample_cols].head(200), width="stretch", hide_index=True)


if __name__ == "__main__":
    main()
