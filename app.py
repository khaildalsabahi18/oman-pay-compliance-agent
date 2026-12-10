import streamlit as st
import pandas as pd
import numpy as np
import json
import os
import re
from datetime import datetime

st.set_page_config(page_title="Autonomous HR Rewards & Extra-Time Agent", page_icon="🤖", layout="wide")

# ==============================================================================
# 1. LOAD & AUTO-NORMALIZE DATASET
# ==============================================================================
@st.cache_data
def load_data():
    try:
        raw_df = pd.read_csv("dataset.csv")
    except Exception:
        return pd.DataFrame()

    if raw_df is None or raw_df.empty:
        return pd.DataFrame()

    col_map = {}
    for c in raw_df.columns:
        cl = str(c).strip().lower().replace("_", "").replace(" ", "")
        if cl in ["empid", "employeeid", "id"]:
            col_map[c] = "EmpID"
        elif cl in ["name", "fullname", "employeename"]:
            col_map[c] = "Name"
        elif cl in ["department", "dept"]:
            col_map[c] = "Department"
        elif cl in ["grade", "jobgrade"]:
            col_map[c] = "Grade"
        elif "basesalary" in cl or cl == "salary":
            col_map[c] = "BaseSalary_OMR"
        elif "bonus" in cl:
            col_map[c] = "Bonus_OMR"
        elif "housing" in cl:
            col_map[c] = "HousingAllow_OMR"
        elif "transport" in cl:
            col_map[c] = "TransportAllow_OMR"
        elif "health" in cl:
            col_map[c] = "HealthCover_OMR"
        elif "pension" in cl or "spf" in cl:
            col_map[c] = "PensionContrib_OMR"
        elif "flight" in cl or "ticket" in cl:
            col_map[c] = "FlightTickets_OMR"
        elif "wellness" in cl or "perk" in cl:
            col_map[c] = "WellnessPerks_OMR"
        elif "national" in cl:
            col_map[c] = "Nationality"
        elif cl == "age":
            col_map[c] = "Age"
        elif "service" in cl or "tenure" in cl:
            col_map[c] = "YearsOfService"

    df_clean = raw_df.rename(columns=col_map).copy()

    if "EmpID" not in df_clean.columns:
        df_clean["EmpID"] = [f"EMP{201 + i}" for i in range(len(df_clean))]
    df_clean["EmpID"] = df_clean["EmpID"].astype(str).str.strip().str.upper()

    if "Name" not in df_clean.columns:
        df_clean["Name"] = [f"Employee {i + 1}" for i in range(len(df_clean))]
    if "Department" not in df_clean.columns:
        df_clean["Department"] = "Operations"
    if "Grade" not in df_clean.columns:
        df_clean["Grade"] = "G2"

    for num_col, default_val in [
        ("BaseSalary_OMR", 800.0),
        ("Bonus_OMR", 50.0),
        ("HousingAllow_OMR", 150.0),
        ("TransportAllow_OMR", 60.0),
        ("HealthCover_OMR", 35.0),
        ("PensionContrib_OMR", 88.0),
        ("FlightTickets_OMR", 25.0),
        ("WellnessPerks_OMR", 15.0),
    ]:
        if num_col not in df_clean.columns:
            df_clean[num_col] = default_val
        else:
            df_clean[num_col] = pd.to_numeric(df_clean[num_col], errors="coerce").fillna(default_val)

    if "Nationality" not in df_clean.columns:
        df_clean["Nationality"] = df_clean["PensionContrib_OMR"].apply(
            lambda x: "Omani" if float(x) > 0 else "Expatriate"
        )
    if "Age" not in df_clean.columns:
        np.random.seed(42)
        df_clean["Age"] = np.random.randint(26, 52, size=len(df_clean))
    if "YearsOfService" not in df_clean.columns:
        df_clean["YearsOfService"] = df_clean["Age"].apply(lambda a: max(1, int(a) - 24))

    return df_clean


df = load_data()

if df.empty:
    st.error("⚠️ 'dataset.csv' was not found or is empty. Please ensure 'dataset.csv' is in your GitHub repository.")
    st.stop()

# ==============================================================================
# 2. STATUTORY CONSTANTS & SHARED AGENT MEMORY
# ==============================================================================
SPF_EMPLOYER_RATE = 0.11       # Fixed Omani Social Protection Law (RD 52/2023)
SPF_EMPLOYEE_RATE = 0.075      # Fixed Omani Social Protection Law (RD 52/2023)
RETIREMENT_AGE = 60            # Official Retirement Age
MAX_DAILY_OT_HOURS = 4.0       # Oman Labour Law daily cap (RD 53/2023): max 4h/day
MAX_WEEKLY_OT_HOURS = 20.0     # Weekly operational cap (e.g., 4h/day * 5 workdays)
MAX_MONTHLY_OT_HOURS = 80.0    # Oman Labour Law monthly cap (RD 53/2023): max 80h/month
STATE_FILE = "agent_shared_state.json"


@st.cache_resource
def get_shared_agent_store():
    default_store = {
        "hr_ot_campaigns": [],
        "emp_ot_requests": [],
        "approved_ot_ledger": {},
        "agent_reasoning_log": [
            "🤖 [System Boot] Autonomous HR Compensation & Extra-Time Agent initialized."
        ],
    }
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    for k, v in default_store.items():
                        if k not in data or not isinstance(data[k], type(v)):
                            data[k] = v
                    return data
        except Exception:
            pass
    return default_store


shared_store = get_shared_agent_store()


def save_shared_store():
    try:
        with open(STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(shared_store, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def log_agent_action(message):
    try:
        timestamp = datetime.now().strftime("%H:%M:%S")
        shared_store.setdefault("agent_reasoning_log", [])
        shared_store["agent_reasoning_log"].insert(0, f"🤖 [{timestamp}] {message}")
        save_shared_store()
    except Exception:
        pass


def get_employee_row(emp_id):
    clean_id = str(emp_id or "").strip().upper()
    matches = df[df["EmpID"] == clean_id]
    if matches.empty:
        return None
    return matches.iloc[0]


def compute_emp_ot_payout(emp_id, hours, ot_type):
    emp = get_employee_row(emp_id)
    if emp is None:
        return 0.0
    base_sal = float(emp["BaseSalary_OMR"])
    hourly_rate = base_sal / 240.0
    mult = 1.50 if "Night" in str(ot_type) else 1.25
    return round(hourly_rate * mult * float(hours), 2)


def compute_campaign_estimated_cost(department, headcount, hours, ot_type):
    if str(department) == "All Departments":
        sub = df
    else:
        sub = df[df["Department"].astype(str).str.lower() == str(department).lower()]
        if sub.empty:
            sub = df
    avg_base = float(sub["BaseSalary_OMR"].mean())
    avg_hourly = avg_base / 240.0
    mult = 1.50 if "Night" in str(ot_type) else 1.25
    per_worker_est = round(avg_hourly * mult * float(hours), 2)
    total_est = round(per_worker_est * int(headcount), 2)
    return per_worker_est, total_est


# ==============================================================================
# 3. AUTHENTICATION PORTAL (ID & PASSWORD + ONE-CLICK SHORTCUTS)
# ==============================================================================
first_emp_id = str(df.iloc[0]["EmpID"]).strip().upper()

if "auth_role" not in st.session_state:
    st.session_state.auth_role = None
if "auth_emp_id" not in st.session_state or get_employee_row(st.session_state.auth_emp_id) is None:
    st.session_state.auth_emp_id = first_emp_id

if st.session_state.auth_role is None:
    st.markdown("<br>", unsafe_allow_html=True)
    st.title("🤖 Autonomous Total Rewards & Extra-Time AI Agent")
    st.caption("MNGT3557: Compensation and Performance Management | Group G08 | Oman Labour & SPF Compliance")
    st.divider()

    st.subheader("🔐 Portal Login — Enter Credentials or Use One-Click Demo Shortcut")

    col_hr, col_emp = st.columns(2, gap="large")

    with col_hr:
        with st.container(border=True):
            st.markdown("### 🏢 HR Specialist Login")
            st.caption("Demo Credentials: ID `HR01` | Password `hr123`")
            hr_id_input = st.text_input("HR Specialist ID:", value="HR01", key="login_hr_id")
            hr_pw_input = st.text_input("Password:", value="hr123", type="password", key="login_hr_pw")

            b_hr1, b_hr2 = st.columns(2)
            if b_hr1.button("🔓 Sign In (HR)", type="primary", use_container_width=True):
                if hr_id_input.strip().upper() == "HR01" and hr_pw_input == "hr123":
                    st.session_state.auth_role = "HR"
                    st.rerun()
                else:
                    st.error("❌ Invalid HR credentials. Use `HR01` / `hr123`.")
            if b_hr2.button("⚡ Quick Demo (HR01)", use_container_width=True):
                st.session_state.auth_role = "HR"
                st.rerun()

    with col_emp:
        with st.container(border=True):
            st.markdown("### 👤 Employee Self-Service Login")
            st.caption(f"Demo Credentials: ID `{first_emp_id}` (or `EMP201`..`EMP220`) | Password `emp123`")
            emp_id_input = st.text_input("Employee ID:", value=first_emp_id, key="login_emp_id")
            emp_pw_input = st.text_input("Password:", value="emp123", type="password", key="login_emp_pw")

            b_emp1, b_emp2 = st.columns(2)
            if b_emp1.button("🔓 Sign In (Employee)", type="primary", use_container_width=True):
                clean_id = emp_id_input.strip().upper()
                if get_employee_row(clean_id) is not None and emp_pw_input == "emp123":
                    st.session_state.auth_role = "Employee"
                    st.session_state.auth_emp_id = clean_id
                    st.rerun()
                else:
                    st.error(f"❌ Invalid Employee ID or password. Try `{first_emp_id}` / `emp123`.")
            if b_emp2.button(f"⚡ Quick Demo ({first_emp_id})", use_container_width=True):
                st.session_state.auth_role = "Employee"
                st.session_state.auth_emp_id = first_emp_id
                st.rerun()

    st.stop()


# ==============================================================================
# 4. CALCULATION ENGINES (12-MONTH PAYROLL & OMANI SPF PENSION)
# ==============================================================================
def generate_annual_payroll_history(emp_record):
    months = [
        "January", "February", "March", "April", "May", "June",
        "July", "August", "September", "October", "November", "December"
    ]
    emp_id = str(emp_record["EmpID"]).upper()
    base_sal = float(emp_record["BaseSalary_OMR"])
    allowances = float(emp_record["HousingAllow_OMR"]) + float(emp_record["TransportAllow_OMR"])
    hourly_rate = base_sal / 240.0
    is_national = str(emp_record.get("Nationality", "Omani")).strip().lower() == "omani"

    monthly_pension_employer = (base_sal * SPF_EMPLOYER_RATE) if is_national else 0.0
    health_cover = float(emp_record["HealthCover_OMR"])
    perks = float(emp_record["FlightTickets_OMR"]) + float(emp_record["WellnessPerks_OMR"])

    ledger_map = shared_store.get("approved_ot_ledger", {})
    ledger_entry = ledger_map.get(emp_id, {"day": 0.0, "night": 0.0})
    seed_val = sum(ord(c) for c in emp_id) % 100000
    rng = np.random.default_rng(seed_val)

    records = []
    for idx, m in enumerate(months):
        if idx == 11:
            day_ot_hrs = float(ledger_entry.get("day", 0.0))
            night_ot_hrs = float(ledger_entry.get("night", 0.0))
            monthly_bonus = float(emp_record["Bonus_OMR"]) * 1.5
        else:
            day_ot_hrs = float(rng.choice([0, 5, 8, 12], p=[0.25, 0.35, 0.25, 0.15]))
            night_ot_hrs = float(rng.choice([0, 4, 8], p=[0.65, 0.25, 0.10]))
            base_bonus = float(emp_record["Bonus_OMR"])
            if m == "June":
                monthly_bonus = base_bonus * 1.5
            elif m in ["July", "August"]:
                monthly_bonus = base_bonus * 0.5
            else:
                monthly_bonus = base_bonus

        ot_pay = (day_ot_hrs * hourly_rate * 1.25) + (night_ot_hrs * hourly_rate * 1.50)
        direct_cash = base_sal + ot_pay + monthly_bonus
        social_protections = health_cover + monthly_pension_employer
        total_month_rewards = direct_cash + allowances + social_protections + perks

        records.append({
            "Month": f"★ {m} (Active)" if idx == 11 else m,
            "Base_Salary": round(base_sal, 2),
            "Day_OT_Hrs": round(day_ot_hrs, 1),
            "Night_OT_Hrs": round(night_ot_hrs, 1),
            "OT_Pay": round(ot_pay, 2),
            "Incentive_Bonus": round(monthly_bonus, 2),
            "Cash_Allowances": round(allowances, 2),
            "SPF_Pension": round(monthly_pension_employer, 2),
            "Health_Insurance": round(health_cover, 2),
            "Perks_Subsidies": round(perks, 2),
            "Net_Cash_Pay": round(direct_cash + allowances, 2),
            "Total_Rewards_Value": round(total_month_rewards, 2),
        })
    return pd.DataFrame(records)


def _get_emp_component_values(emp_record, comp_key):
    m_df = generate_annual_payroll_history(emp_record)
    total_ann_pkg = float(m_df["Total_Rewards_Value"].sum())
    if comp_key == "health":
        dec_val = float(emp_record["HealthCover_OMR"])
        ann_val = float(m_df["Health_Insurance"].sum())
    elif comp_key == "housing":
        dec_val = float(emp_record["HousingAllow_OMR"])
        ann_val = dec_val * 12.0
    elif comp_key == "transport":
        dec_val = float(emp_record["TransportAllow_OMR"])
        ann_val = dec_val * 12.0
    elif comp_key == "bonus":
        dec_val = float(m_df.iloc[11]["Incentive_Bonus"])
        ann_val = float(m_df["Incentive_Bonus"].sum())
    elif comp_key == "flight":
        dec_val = float(emp_record["FlightTickets_OMR"]) + float(emp_record["WellnessPerks_OMR"])
        ann_val = float(m_df["Perks_Subsidies"].sum())
    elif comp_key == "spf":
        dec_val = float(m_df.iloc[11]["SPF_Pension"])
        ann_val = float(m_df["SPF_Pension"].sum())
    else:
        dec_val = float(emp_record["BaseSalary_OMR"])
        ann_val = float(m_df["Base_Salary"].sum())
    return dec_val, ann_val, total_ann_pkg


def build_component_brief(emp_id, comp_key):
    emp = get_employee_row(emp_id)
    if emp is None:
        return f"Employee ID `{emp_id}` was not found."
    dec_val, ann_val, total_ann_pkg = _get_emp_component_values(emp, comp_key)

    meta = {
        "health": ("Health Insurance / Medical Allowance (علاوة التأمين الصحي)", "Employer-sponsored private medical insurance coverage."),
        "housing": ("Housing Allowance (بدل السكن)", "Fixed monthly direct cash housing allowance."),
        "transport": ("Transportation Allowance (بدل النقل)", "Fixed monthly direct cash commuting allowance."),
        "bonus": ("Performance & Seasonal Bonus (المكافآت والحوافز)", "Includes standard monthly performance incentives plus 1.5x mid-year (June) and year-end (December) boosts."),
        "flight": ("Annual Flight Tickets & Wellness Perks (تذاكر السفر والمزايا)", "Annual airfare subsidy and employee wellness benefits."),
        "spf": (
            "Oman Social Protection Fund Pension (مساهمة صندوق الحماية الاجتماعية)",
            "11.0% statutory employer contribution under Royal Decree 52/2023."
            if str(emp.get("Nationality", "Omani")).strip().lower() == "omani"
            else "Expatriate employee: exempt from SPF pension (covered under EOSG)."
        ),
    }
    title, note = meta.get(comp_key, ("Base Salary (الراتب الأساسي)", "Core fixed monthly base compensation."))
    share_pct = (ann_val / total_ann_pkg * 100) if total_ann_pkg > 0 else 0.0

    return (
        f"### 📋 {title}\n"
        f"**Employee:** {emp['Name']} (`{emp['EmpID']}`) | **Department:** {emp['Department']}\n\n"
        f"- **Current Month (December):** **OMR {dec_val:,.2f}**\n"
        f"- **Annual Total (12 Months):** **OMR {ann_val:,.2f}**\n"
        f"- **Share of Total Rewards Package:** **{share_pct:.1f}%** *(out of OMR {total_ann_pkg:,.2f} annual total investment)*\n"
        f"- **Policy Note:** {note}"
    )


def build_all_employees_component_brief(comp_key):
    titles = {
        "health": "Health Insurance / Medical Allowance — All Employees",
        "housing": "Housing Allowance — All Employees",
        "transport": "Transportation Allowance — All Employees",
        "bonus": "Performance & Seasonal Bonus — All Employees",
        "flight": "Flight Tickets & Wellness Perks — All Employees",
        "spf": "Oman Social Protection Fund (SPF) Employer Share (11.0%) — All Employees",
    }
    title = titles.get(comp_key, "Compensation Component — All Employees")

    rows = []
    total_dec = 0.0
    total_ann = 0.0
    total_workforce_pkg = 0.0
    omani_eligible_cnt = 0

    for _, emp in df.iterrows():
        dec_v, ann_v, pkg_v = _get_emp_component_values(emp, comp_key)
        is_nat = str(emp.get("Nationality", "Omani")).strip().lower() == "omani"
        if comp_key == "spf" and is_nat:
            omani_eligible_cnt += 1
        total_dec += dec_v
        total_ann += ann_v
        total_workforce_pkg += pkg_v
        rows.append({
            "EmpID": emp["EmpID"],
            "Name": emp["Name"],
            "Department": emp["Department"],
            "Nationality": emp["Nationality"],
            "December_OMR": round(dec_v, 2),
            "Annual_OMR": round(ann_v, 2),
        })

    share_pct = (total_ann / total_workforce_pkg * 100) if total_workforce_pkg > 0 else 0.0
    extra_line = (
        f"- **Eligible Omani Nationals (11.0% SPF):** **{omani_eligible_cnt}** of **{len(df)}** employees *(Expatriates: {len(df) - omani_eligible_cnt} — covered under EOSG)*\n"
        if comp_key == "spf" else ""
    )

    summary_md = (
        f"### 📋 {title}\n"
        f"**Scope:** All **{len(df)}** employees across all departments\n\n"
        f"- **Total Current Month (December):** **OMR {total_dec:,.2f}**\n"
        f"- **Total Annual (12 Months):** **OMR {total_ann:,.2f}**\n"
        f"- **Share of Total Workforce Rewards Budget:** **{share_pct:.1f}%** *(out of OMR {total_workforce_pkg:,.2f} annual total)*\n"
        f"{extra_line}"
    )
    return summary_md, pd.DataFrame(rows)


def render_employee_statement_card(emp_id, unique_key="0"):
    try:
        emp_record = get_employee_row(emp_id)
        if emp_record is None:
            st.error(f"Employee ID `{emp_id}` was not found in the workforce registry.")
            return

        monthly_df = generate_annual_payroll_history(emp_record)
        annual_base = float(monthly_df["Base_Salary"].sum())
        annual_ot = float(monthly_df["OT_Pay"].sum())
        annual_bonus = float(monthly_df["Incentive_Bonus"].sum())
        annual_pension = float(monthly_df["SPF_Pension"].sum())
        annual_total_rewards = float(monthly_df["Total_Rewards_Value"].sum())
        multiplier = (annual_total_rewards / annual_base) if annual_base > 0 else 0.0
        base_share = (annual_base / annual_total_rewards) * 100 if annual_total_rewards > 0 else 0.0

        st.markdown(f"#### 📊 Total Rewards & Pension Statement: **{emp_record['Name']} ({emp_record['EmpID']})**")
        st.caption(f"Department: **{emp_record['Department']}** | Grade: **{emp_record['Grade']}** | Status: **{emp_record['Nationality']}**")

        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Annual Base Salary", f"OMR {annual_base:,.2f}")
        c2.metric("Annual Overtime Pay", f"OMR {annual_ot:,.2f}", delta=f"{monthly_df['Day_OT_Hrs'].sum() + monthly_df['Night_OT_Hrs'].sum():.1f} hrs")
        c3.metric("Total Rewards Value", f"OMR {annual_total_rewards:,.2f}")
        c4.metric("Package Multiplier", f"{multiplier:.2f}x Base")

        st.dataframe(monthly_df, use_container_width=True, hide_index=True)

        st.markdown("##### 🛡️ Oman Social Protection Fund (SPF) & Retirement Forecast")
        age = int(emp_record.get("Age", 32))
        service_years = int(emp_record.get("YearsOfService", 8))
        years_to_retire = max(0, RETIREMENT_AGE - age)
        base_sal = float(emp_record["BaseSalary_OMR"])
        is_omani = str(emp_record.get("Nationality", "Omani")).strip().lower() == "omani"

        if is_omani:
            emp_lifetime = base_sal * SPF_EMPLOYEE_RATE * 12 * service_years
            comp_lifetime = base_sal * SPF_EMPLOYER_RATE * 12 * service_years
            total_fund = emp_lifetime + comp_lifetime
            accrual_rate = min(0.80, (service_years + years_to_retire) * 0.02)
            est_pension = base_sal * accrual_rate

            pension_df = pd.DataFrame({
                "Retirement Metric": [
                    "Current Age / Official Retirement Age",
                    "Completed Service / Remaining Years",
                    "Employee Cumulative Contributions (7.5% Statutory)",
                    "Employer Cumulative Contributions (11.0% Statutory)",
                    "Total Accumulated SPF Value to Date",
                    "Projected Monthly Pension at Age 60",
                ],
                "Value": [
                    f"{age} yrs / {RETIREMENT_AGE} yrs",
                    f"{service_years} yrs completed / {years_to_retire} yrs remaining",
                    f"OMR {emp_lifetime:,.2f}",
                    f"OMR {comp_lifetime:,.2f}",
                    f"OMR {total_fund:,.2f}",
                    f"OMR {est_pension:,.2f} / month ({accrual_rate*100:.0f}% of Base)",
                ],
            })
            st.dataframe(pension_df, use_container_width=True, hide_index=True)
        else:
            st.info("ℹ️ Expatriate Employee: Covered under Oman Labour Law End-of-Service Gratuity (EOSG) instead of SPF Pension.")

        col_c, col_s = st.columns([1.1, 0.9])
        with col_c:
            st.line_chart(monthly_df.set_index("Month")[["Net_Cash_Pay", "Total_Rewards_Value"]])
        with col_s:
            summary_txt = (
                f"TOTAL REWARDS STATEMENT - {emp_record['Name']} ({emp_record['EmpID']})\n"
                f"Department: {emp_record['Department']} | Grade: {emp_record['Grade']}\n"
                f"Annual Base Salary: OMR {annual_base:,.2f} ({base_share:.1f}% of package)\n"
                f"Annual Overtime: OMR {annual_ot:,.2f}\n"
                f"Annual Bonuses: OMR {annual_bonus:,.2f}\n"
                f"Annual Allowances: OMR {monthly_df['Cash_Allowances'].sum():,.2f}\n"
                f"Annual Employer SPF Pension (11%): OMR {annual_pension:,.2f}\n"
                f"Annual Health & Perks: OMR {(monthly_df['Health_Insurance'].sum() + monthly_df['Perks_Subsidies'].sum()):,.2f}\n"
                f"GRAND TOTAL REWARDS INVESTMENT: OMR {annual_total_rewards:,.2f}\n"
            )
            st.success(f"💡 **Agent Insight:** Direct base salary is **{base_share:.1f}%** of total investment; indirect benefits & allowances add **OMR {(annual_total_rewards - annual_base):,.2f}** annually.")
            st.download_button(
                label="📥 Download Statement (.txt)",
                data=summary_txt,
                file_name=f"Statement_{emp_record['EmpID']}.txt",
                mime="text/plain",
                key=f"dl_{emp_record['EmpID']}_{unique_key}",
            )
    except Exception as exc:
        st.warning(f"⚠️ Statement display fallback: {exc}")


def render_workforce_audit_card():
    try:
        df_calc = df.copy()
        ot_costs = []
        ledger_map = shared_store.get("approved_ot_ledger", {})
        for _, r in df_calc.iterrows():
            eid = str(r["EmpID"]).upper()
            hr_rate = float(r["BaseSalary_OMR"]) / 240.0
            led = ledger_map.get(eid, {"day": 0.0, "night": 0.0})
            ot_costs.append((float(led.get("day", 0.0)) * hr_rate * 1.25) + (float(led.get("night", 0.0)) * hr_rate * 1.50))
        df_calc["Agent_OT_Dec_OMR"] = ot_costs

        def calc_ann(r):
            base = float(r["BaseSalary_OMR"])
            is_nat = str(r.get("Nationality", "Omani")).strip().lower() == "omani"
            pen = (base * SPF_EMPLOYER_RATE) if is_nat else 0.0
            m_tot = (
                base
                + float(r["Bonus_OMR"])
                + float(r["HousingAllow_OMR"])
                + float(r["TransportAllow_OMR"])
                + float(r["HealthCover_OMR"])
                + pen
                + float(r["FlightTickets_OMR"])
                + float(r["WellnessPerks_OMR"])
            )
            return (m_tot * 12.0) + float(r["Agent_OT_Dec_OMR"])

        df_calc["TotalAnnual_OMR"] = df_calc.apply(calc_ann, axis=1)
        df_calc["TotalMonthly_OMR"] = df_calc["TotalAnnual_OMR"] / 12.0

        k1, k2, k3, k4 = st.columns(4)
        k1.metric("Workforce Size", len(df_calc))
        k2.metric("Agent-Verified OT (Dec)", f"OMR {df_calc['Agent_OT_Dec_OMR'].sum():,.2f}")
        k3.metric("Monthly Total Rewards", f"OMR {df_calc['TotalMonthly_OMR'].sum():,.2f}")
        k4.metric("Annual Rewards Budget", f"OMR {df_calc['TotalAnnual_OMR'].sum():,.2f}")

        st.dataframe(
            df_calc[["EmpID", "Name", "Department", "Grade", "Nationality", "BaseSalary_OMR", "Agent_OT_Dec_OMR", "TotalMonthly_OMR", "TotalAnnual_OMR"]],
            use_container_width=True,
            hide_index=True,
        )
        st.bar_chart(df_calc.groupby("Department")["TotalMonthly_OMR"].sum())
    except Exception as exc:
        st.warning(f"⚠️ Audit display fallback: {exc}")


# ==============================================================================
# 5. INTENT PARSER (WORD-BOUNDARY SAFE + DAILY & MONTHLY OT CAP GUARDRAIL)
# ==============================================================================
def parse_agent_command(prompt_text, active_role, active_emp_id):
    text = str(prompt_text or "").strip()
    low = text.lower()

    emp_match = re.search(r"\b(?:emp\s*)?(20\d|21\d|220)\b", low)
    if active_role == "Employee":
        extracted_emp = active_emp_id
    else:
        extracted_emp = f"EMP{emp_match.group(1)}" if emp_match else first_emp_id

    all_scope_keywords = [
        "all", "every", "everyone", "employees", "staff", "workforce", "company",
        "كل", "الكل", "الجميع", "الموظفين", "موظفي", "الشركة",
    ]
    wants_all_employees = (active_role == "HR") and (emp_match is None) and any(
        re.search(rf"(?<!\w){re.escape(k)}(?!\w)", low) if k.isascii() else (k in low)
        for k in all_scope_keywords
    )

    comp_map = {
        "health": ["health", "medical", "insurance", "صحة", "الصحية", "الصحي", "تأمين", "علاج"],
        "housing": ["housing", "rent", "accommodation", "سكن", "السكن"],
        "transport": ["transport", "car", "commute", "نقل", "النقل", "مواصلات"],
        "bonus": ["bonus", "incentive", "بونص", "مكافأة", "مكافآت", "حوافز"],
        "flight": ["flight", "ticket", "wellness", "perk", "تذاكر", "سفر", "مزايا"],
        "spf": ["pension", "spf", "retire", "تقاعد", "حماية", "معاش"],
    }
    for comp_key, kw_list in comp_map.items():
        matched_comp = any(
            re.search(rf"\b{re.escape(k)}\b", low) if k.isascii() else (k in low)
            for k in kw_list
        )
        if matched_comp and not any(
            x in low for x in ["full statement", "all rewards", "12 month", "12-month", "annual total rewards", "كشف شامل"]
        ):
            if wants_all_employees:
                summary_text, breakdown_df = build_all_employees_component_brief(comp_key)
                return {
                    "intent": "all_component_brief",
                    "component": comp_key,
                    "breakdown_df": breakdown_df,
                    "reply": summary_text,
                }
            brief_text = build_component_brief(extracted_emp, comp_key)
            return {
                "intent": "component_brief",
                "emp_id": extracted_emp,
                "component": comp_key,
                "reply": brief_text,
            }

    statement_keywords = ["statement", "reward", "rewards", "salary", "pay", "كشف", "راتب", "رواتب", "مكافآت"]
    audit_keywords = ["audit", "budget", "company", "workforce", "department", "summary", "total cost", "highest", "average", "ميزانية", "الشركة", "الاقسام", "تدقيق", "ملخص"]

    has_statement_kw = any(
        re.search(rf"\b{re.escape(k)}\b", low) if k.isascii() else (k in low)
        for k in statement_keywords
    )
    has_audit_kw = any(
        re.search(rf"\b{re.escape(k)}\b", low) if k.isascii() else (k in low)
        for k in audit_keywords
    )

    if emp_match or (has_statement_kw and not wants_all_employees and active_role == "Employee"):
        return {
            "intent": "employee_statement",
            "emp_id": extracted_emp,
            "reply": f"Here is the full 12-month Total Rewards & Omani SPF Pension forecast for **{extracted_emp}**:",
        }

    if has_audit_kw or (has_statement_kw and wants_all_employees) or (has_statement_kw and active_role == "HR"):
        if active_role == "Employee":
            return {
                "intent": "employee_statement",
                "emp_id": active_emp_id,
                "reply": f"🔒 **Role Privacy Guardrail:** Company-wide audits are restricted to HR Specialists. Here is your personal Total Rewards & SPF Pension statement (**{active_emp_id}**):",
            }
        return {
            "intent": "workforce_audit",
            "reply": "Here is the live organization-wide compensation budget and workforce compliance audit:",
        }

    dept = "All Departments"
    if any(k in low for k in ["operat", "ops", "عمليات", "التشغيل"]):
        dept = "Operations"
    elif re.search(r"\b(it|tech)\b", low) or any(k in low for k in ["تقنية", "معلومات"]):
        dept = "IT"
    elif any(k in low for k in ["fin", "money", "account", "مالية", "محاسبة"]):
        dept = "Finance"
    elif any(k in low for k in ["logis", "supply", "لوجست", "امداد"]):
        dept = "Logistics"
    elif re.search(r"\bhr\b", low) and any(k in low for k in ["dept", "department", "قسم", "in hr", "for hr"]):
        dept = "HR"

    ot_type = "Night Overtime (1.50x)" if any(k in low for k in ["night", "evening", "1.5", "ليل", "مسائ"]) else "Day Overtime (1.25x)"

    headcount = 2
    hours = 4.0
    hc_match = re.search(r"(\d+)\s*(?:worker|workers|wnat|staff|emp|employee|employees|people|guys|person|عمال|عامل|موظف|موظفين|اشخاص)", low)
    if hc_match:
        headcount = max(1, int(hc_match.group(1)))

    hr_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:hour|hours|hrs|hr|h|ov|ot|ساعة|ساعات|ساعه)", low)
    if hr_match:
        hours = float(hr_match.group(1))
    else:
        nums = re.findall(r"\b\d+(?:\.\d+)?\b", low)
        filtered_nums = [float(n) for n in nums if not (201 <= float(n) <= 220)]
        if len(filtered_nums) >= 2:
            headcount = max(1, int(filtered_nums[0]))
            hours = float(filtered_nums[1])
        elif len(filtered_nums) == 1:
            hours = float(filtered_nums[0])

    ot_pattern = r"\b(?:ot|ov|overtime|over\s*time|extra\s*(?:time|shift|hours?)|workers?|wnat|dispatch)\b|ساعات|اضافي|إضافي|اوفر|عمال|موظفين|محتاج|ابي|اريد"
    if re.search(ot_pattern, low):
        ledger_map = shared_store.get("approved_ot_ledger", {})
        current_led = ledger_map.get(active_emp_id, {"day": 0.0, "night": 0.0, "weekly_used": 0.0})
        already_approved = float(current_led.get("day", 0.0)) + float(current_led.get("night", 0.0))
        weekly_used = float(current_led.get("weekly_used", 0.0))

        if (
            hours <= 0
            or hours > MAX_DAILY_OT_HOURS
            or hours > MAX_MONTHLY_OT_HOURS
            or (active_role == "Employee" and (already_approved + hours) > MAX_MONTHLY_OT_HOURS)
        ):
            return {
                "intent": "compliance_blocked",
                "hours": hours,
                "reply": (
                    f"⛔ **Oman Labour Law Compliance Block (Royal Decree 53/2023):**\n"
                    f"Your request for **{hours} overtime hours** exceeds the statutory maximum threshold (**{MAX_DAILY_OT_HOURS:.0f} hours/day** or **{MAX_MONTHLY_OT_HOURS:.0f} hours/month** cap; current approved December balance: **{already_approved:.1f} hrs**).\n\n"
                    f"Please submit a compliant request within the legal limit (e.g., **up to {MAX_DAILY_OT_HOURS:.0f} hours/day**)."
                ),
            }

        if active_role == "Employee" and not re.search(r"\b(?:workers?|staff|dispatch)\b|عمال|موظفين", low):
            est_earnings = compute_emp_ot_payout(active_emp_id, hours, ot_type)
            remaining_weekly = max(0.0, MAX_WEEKLY_OT_HOURS - (weekly_used + hours))
            return {
                "intent": "request_ot",
                "emp_id": active_emp_id,
                "department": dept,
                "headcount": 1,
                "hours": hours,
                "ot_type": ot_type,
                "est_payout": est_earnings,
                "remaining_weekly": remaining_weekly,
                "reason": text,
                "reply": (
                    f"✅ **Compliance Verified & Request Submitted!**\n"
                    f"- **Requested Extra Time:** {hours} hrs ({ot_type})\n"
                    f"- **Your Expected Overtime Bonus:** **OMR {est_earnings:,.2f}** (calculated at `{1.50 if 'Night' in ot_type else 1.25}x` of your hourly base rate, credited to your **December** payroll upon HR approval).\n"
                    f"- **Weekly Balance:** سيتبقى لك **{remaining_weekly:.1f}** ساعة عمل إضافي هذا الأسبوع."
                ),
            }
        else:
            per_worker_est, total_est = compute_campaign_estimated_cost(dept, headcount, hours, ot_type)
            return {
                "intent": "dispatch_ot",
                "emp_id": extracted_emp,
                "department": dept,
                "headcount": headcount,
                "hours": hours,
                "ot_type": ot_type,
                "per_worker_est": per_worker_est,
                "total_est_cost": total_est,
                "reply": (
                    f"✅ **Compliance Verified & Extra-Time Campaign Dispatched!**\n"
                    f"- **Target Scope:** {headcount} worker(s) in **{dept}** for **{hours} hrs** ({ot_type})\n"
                    f"- **Financial Impact Estimate:** **OMR {total_est:,.2f}** total company cost (~**OMR {per_worker_est:,.2f}** overtime bonus per employee based on department hourly rates; exact payout locks in as each employee accepts)."
                ),
            }

    top_emp = df.loc[df["BaseSalary_OMR"].idxmax()]
    avg_sal = float(df["BaseSalary_OMR"].mean())
    omani_cnt = int((df["Nationality"].astype(str).str.lower() == "omani").sum())
    return {
        "intent": "general_qa",
        "reply": (
            f"I analyzed your query across our **{len(df)}-employee** workforce registry:\n"
            f"- **Average Monthly Base Salary:** OMR {avg_sal:,.2f}\n"
            f"- **Highest Base Earner:** {top_emp['Name']} ({top_emp['EmpID']}, {top_emp['Department']}) at OMR {float(top_emp['BaseSalary_OMR']):,.2f}/mo\n"
            f"- **Workforce Split:** {omani_cnt} Omani nationals (11% statutory SPF Pension) and {len(df) - omani_cnt} Expatriates (EOSG).\n\n"
            f"You can also ask me about **specific allowances** (e.g., *health insurance*, *SPF for all employees*), **dispatch overtime workers**, or **generate full 12-month statements**."
        ),
    }


# ==============================================================================
# 6. SIDEBAR & MAIN WORKSPACE
# ==============================================================================
role_key = st.session_state.auth_role
active_emp_id = st.session_state.auth_emp_id
active_emp_row = get_employee_row(active_emp_id)
if active_emp_row is None:
    active_emp_id = first_emp_id
    st.session_state.auth_emp_id = first_emp_id
    active_emp_row = get_employee_row(first_emp_id)

with st.sidebar:
    st.title("🤖 HR AI Agent Control")
    st.caption("MNGT3557 | Topic 8 Autonomous Agent")

    if role_key == "HR":
        st.success("🏢 Logged in as: **HR Specialist (HR01)**")
    else:
        st.info(f"👤 Logged in as: **{active_emp_row['Name']} ({active_emp_id})**")
        emp_options = [f"{r['EmpID']} - {r['Name']} ({r['Department']})" for _, r in df.iterrows()]
        curr_idx = next((i for i, opt in enumerate(emp_options) if opt.startswith(f"{active_emp_id} -")), 0)
        new_choice = st.selectbox("Switch Employee Profile:", emp_options, index=curr_idx)
        new_id = new_choice.split(" - ")[0].strip().upper()
        if new_id != active_emp_id:
            st.session_state.auth_emp_id = new_id
            st.rerun()

    c_sb1, c_sb2 = st.columns(2)
    if c_sb1.button("🔄 Sync Memory", use_container_width=True):
        st.rerun()
    if c_sb2.button("🚪 Logout / Portal", use_container_width=True):
        st.session_state.auth_role = None
        st.rerun()

    st.divider()
    st.subheader("⚖️ Statutory Omani Rules (Fixed)")
    st.markdown(
        "- **SPF Employer Share:** `11.0%` *(RD 52/2023)*\n"
        "- **SPF Employee Share:** `7.5%` *(RD 52/2023)*\n"
        "- **Official Retirement Age:** `60 Years`\n"
        "- **Day Overtime Rate:** `1.25x` *(Divisor: 240h)*\n"
        "- **Night Overtime Rate:** `1.50x` *(Divisor: 240h)*\n"
        "- **Legal OT Cap:** `4h/day` *(max `80h/month`)*"
    )

    st.divider()
    st.subheader("📜 Live Agent Reasoning Log")
    for item in shared_store.get("agent_reasoning_log", [])[:5]:
        st.caption(item)

context_chat_key = "HR" if role_key == "HR" else active_emp_id

if "chat_histories" not in st.session_state or not isinstance(st.session_state.chat_histories, dict):
    st.session_state.chat_histories = {}

if context_chat_key not in st.session_state.chat_histories:
    if role_key == "HR":
        welcome_msg = (
            "Hello **HR Specialist**! I am your **Autonomous Total Rewards & Extra-Time AI Agent**. "
            "Ask me in English or Arabic to dispatch overtime shifts (with automatic cost estimation), inspect specific allowances for one or all employees (e.g., *SPF for all employees*), or audit annual total rewards:\n"
            "- *\"SPF for all employees\"*\n"
            "- *\"Annual total rewards\"*\n"
            "- *\"I need 4 workers for 3 hours overtime in Operations\"*\n"
            "- *\"Show full statement for EMP201\"*"
        )
    else:
        welcome_msg = (
            f"Hello **{active_emp_row['Name']} ({active_emp_id})**! This is your private **Total Rewards & Extra-Time AI Assistant**.\n"
            f"- Ask *\"What is my health allowance?\"* or *\"كم علاوة الصحة؟\"* for a current-month & annual brief.\n"
            f"- Ask *\"Show full statement\"* for your complete 12-month Total Rewards & SPF Pension forecast.\n"
            f"- Ask *\"I want to request 4 hours night overtime\"* to see your expected bonus and submit to HR."
        )
    st.session_state.chat_histories[context_chat_key] = [
        {"role": "assistant", "content": welcome_msg, "action": None}
    ]

current_chat = st.session_state.chat_histories[context_chat_key]

header_col, clear_col = st.columns([4, 1])
with header_col:
    st.title("🤖 Autonomous Total Rewards & Extra-Time AI Agent")
    st.caption(f"Private Thread Context: **{'🏢 HR Specialist (HR01)' if role_key == 'HR' else f'👤 Employee ({active_emp_id})'}**")
with clear_col:
    st.write("")
    if st.button("🗑️ Clear Thread", use_container_width=True):
        st.session_state.chat_histories.pop(context_chat_key, None)
        st.rerun()

# Proactive Agent Notifications
if role_key == "Employee":
    emp_dept = str(active_emp_row["Department"]).strip()
    offers = [
        c for c in shared_store.get("hr_ot_campaigns", [])
        if (str(c.get("department", "")).lower() == emp_dept.lower() or c.get("department") == "All Departments")
        and active_emp_id not in c.get("accepted_by", [])
        and active_emp_id not in c.get("declined_by", [])
        and (int(c.get("headcount_needed", 0)) - len(c.get("accepted_by", []))) > 0
    ]
    if offers:
        st.warning(f"🔔 **Proactive Agent Alert:** You have **{len(offers)}** extra-time shift invitation(s) from HR!")
        for camp in offers:
            exact_bonus = compute_emp_ot_payout(active_emp_id, camp.get("hours", 0), camp.get("ot_type", "Day"))
            with st.container(border=True):
                c1, c2 = st.columns([2.6, 1])
                c1.markdown(
                    f"**Campaign #{camp.get('id')}** — **{camp.get('hours')} hrs** ({camp.get('ot_type')}) | Dept: **{camp.get('department')}** | Spots left: **{int(camp.get('headcount_needed', 0)) - len(camp.get('accepted_by', []))}**\n\n"
                    f"💰 **Your Overtime Bonus Upon Completion:** **OMR {exact_bonus:,.2f}** *(added to December payroll)*"
                )
                with c2:
                    b1, b2 = st.columns(2)
                    if b1.button("✅ Accept", key=f"acc_{camp.get('id')}_{active_emp_id}", type="primary"):
                        camp.setdefault("accepted_by", []).append(active_emp_id)
                        camp["actual_cost_omr"] = round(float(camp.get("actual_cost_omr", 0.0)) + exact_bonus, 2)
                        ledger_map = shared_store.setdefault("approved_ot_ledger", {})
                        led = ledger_map.setdefault(active_emp_id, {"day": 0.0, "night": 0.0, "weekly_used": 0.0})
                        hrs_val = float(camp.get("hours", 0.0))
                        if "Day" in str(camp.get("ot_type", "")):
                            led["day"] = float(led.get("day", 0.0)) + hrs_val
                        else:
                            led["night"] = float(led.get("night", 0.0)) + hrs_val
                        led["weekly_used"] = float(led.get("weekly_used", 0.0)) + hrs_val
                        log_agent_action(f"{active_emp_id} accepted Campaign #{camp.get('id')} ({camp.get('hours')}h) -> Earned OMR {exact_bonus:,.2f} OT bonus.")
                        st.rerun()
                    if b2.button("❌ Decline", key=f"dec_{camp.get('id')}_{active_emp_id}"):
                        camp.setdefault("declined_by", []).append(active_emp_id)
                        log_agent_action(f"{active_emp_id} declined Campaign #{camp.get('id')}.")
                        st.rerun()

elif role_key == "HR":
    pending_reqs = [r for r in shared_store.get("emp_ot_requests", []) if r.get("status") == "Pending HR Review"]
    if pending_reqs:
        st.info(f"🔔 **Human-in-the-Loop Queue:** **{len(pending_reqs)}** employee extra-time request(s) awaiting your approval.")
        for req in pending_reqs:
            exact_cost = compute_emp_ot_payout(req.get("emp_id", ""), req.get("hours", 0), req.get("ot_type", "Day"))
            with st.container(border=True):
                c1, c2 = st.columns([2.6, 1])
                c1.markdown(
                    f"**{req.get('req_id')}** — **{req.get('emp_name')} ({req.get('emp_id')})** requested **{req.get('hours')} hrs** ({req.get('ot_type')}) | Reason: *{req.get('reason')}*\n\n"
                    f"💵 **Exact Financial Cost to Company:** **OMR {exact_cost:,.2f}** *(Employee OT Bonus for December)*"
                )
                with c2:
                    b1, b2 = st.columns(2)
                    if b1.button("✅ Approve", key=f"app_{req.get('req_id')}", type="primary"):
                        req["status"] = "Approved & Paid"
                        eid = str(req.get("emp_id", "")).upper()
                        ledger_map = shared_store.setdefault("approved_ot_ledger", {})
                        led = ledger_map.setdefault(eid, {"day": 0.0, "night": 0.0, "weekly_used": 0.0})
                        hrs_val = float(req.get("hours", 0.0))
                        if "Day" in str(req.get("ot_type", "")):
                            led["day"] = float(led.get("day", 0.0)) + hrs_val
                        else:
                            led["night"] = float(led.get("night", 0.0)) + hrs_val
                        led["weekly_used"] = float(led.get("weekly_used", 0.0)) + hrs_val
                        log_agent_action(f"HR approved {req.get('req_id')} for {eid} ({req.get('hours')}h) -> Cost OMR {exact_cost:,.2f} added to December payroll.")
                        st.rerun()
                    if b2.button("❌ Reject", key=f"rej_{req.get('req_id')}"):
                        req["status"] = "Rejected"
                        log_agent_action(f"HR rejected {req.get('req_id')} for {req.get('emp_id')}.")
                        st.rerun()

st.markdown("###### ⚡ Quick Agent Commands:")
quick_prompt = None
if role_key == "HR":
    q1, q2, q3 = st.columns(3)
    if q1.button("🛡️ SPF for All Employees", use_container_width=True):
        quick_prompt = "SPF for all employees"
    if q2.button("📢 Dispatch 4 Workers (3h OT)", use_container_width=True):
        quick_prompt = "I want 4 workers for 3 hours overtime"
    if q3.button("📊 Annual Total Rewards", use_container_width=True):
        quick_prompt = "Annual total rewards"
else:
    q1, q2, q3 = st.columns(3)
    if q1.button("🏥 My Health Allowance", use_container_width=True):
        quick_prompt = "What is my health allowance?"
    if q2.button("📄 Full 12-Month Statement", use_container_width=True):
        quick_prompt = f"Show full statement for {active_emp_id}"
    if q3.button("🙋‍♂️ Request 4h Night OT", use_container_width=True):
        quick_prompt = "I want to request 4 hours night overtime for urgent month-end closing"

for idx, msg in enumerate(current_chat):
    with st.chat_message(msg.get("role", "assistant")):
        act = msg.get("action")
        if act and act.get("intent") == "compliance_blocked":
            st.error(msg.get("content", ""))
        else:
            st.markdown(msg.get("content", ""))
        if isinstance(act, dict):
            if act.get("intent") == "all_component_brief" and act.get("breakdown_df") is not None:
                st.dataframe(act["breakdown_df"], use_container_width=True, hide_index=True)
            elif act.get("intent") == "employee_statement":
                render_employee_statement_card(act.get("emp_id", active_emp_id), unique_key=f"{context_chat_key}_{idx}")
            elif act.get("intent") == "workforce_audit":
                render_workforce_audit_card()
            elif act.get("intent") == "dispatch_ot":
                campaigns = shared_store.get("hr_ot_campaigns", [])
                if campaigns:
                    latest = campaigns[0]
                    st.success(
                        f"📡 **Active Campaign #{latest.get('id')}** | Target: **{latest.get('department')}** | Needed: **{latest.get('headcount_needed')} staff** | Hours: **{latest.get('hours')}h ({latest.get('ot_type')})**\n\n"
                        f"💰 **Estimated Budget:** **OMR {float(latest.get('est_cost_omr', 0.0)):,.2f}** | **Accepted:** **{len(latest.get('accepted_by', []))}/{latest.get('headcount_needed')}** | **Confirmed Actual OT Cost:** **OMR {float(latest.get('actual_cost_omr', 0.0)):,.2f}**"
                    )

user_input = st.chat_input(f"Message AI Agent as {context_chat_key}...")
final_prompt = quick_prompt or user_input

if final_prompt:
    current_chat.append({"role": "user", "content": final_prompt, "action": None})
    with st.chat_message("user"):
        st.markdown(final_prompt)

    with st.chat_message("assistant"):
        with st.status("🧠 Agent Reasoning & Executing Workflow...", expanded=False) as status:
            st.write("1. Parsing natural language intent & extracting parameters...")
            result = parse_agent_command(final_prompt, role_key, active_emp_id)
            st.write(f"2. Intent identified: `{result['intent']}` — Calculating financial impact & Omani rules...")

            if result["intent"] == "compliance_blocked":
                log_agent_action(f"Blocked non-compliant OT request ({result['hours']}h) from {active_emp_id if role_key == 'Employee' else 'HR'} under Oman Labour Law cap.")
                st.write("3. Compliance violation detected (exceeds statutory OT limit). Request blocked.")

            elif result["intent"] == "dispatch_ot":
                new_camp = {
                    "id": f"OT-{len(shared_store.get('hr_ot_campaigns', [])) + 501}",
                    "department": result.get("department", "All Departments"),
                    "headcount_needed": int(result.get("headcount", 2)),
                    "hours": float(result.get("hours", 4.0)),
                    "ot_type": result.get("ot_type", "Day Overtime (1.25x)"),
                    "est_cost_omr": float(result.get("total_est_cost", 0.0)),
                    "actual_cost_omr": 0.0,
                    "accepted_by": [],
                    "declined_by": [],
                }
                shared_store.setdefault("hr_ot_campaigns", []).insert(0, new_camp)
                log_agent_action(f"Dispatched Campaign #{new_camp['id']} ({new_camp['headcount_needed']} staff, {new_camp['hours']}h, Est: OMR {new_camp['est_cost_omr']:,.2f}) to {new_camp['department']}.")
                st.write(f"3. Campaign #{new_camp['id']} dispatched with estimated cost OMR {new_camp['est_cost_omr']:,.2f}.")

            elif result["intent"] == "request_ot":
                new_req = {
                    "req_id": f"REQ-{len(shared_store.get('emp_ot_requests', [])) + 101}",
                    "emp_id": active_emp_id,
                    "emp_name": active_emp_row["Name"],
                    "department": active_emp_row["Department"],
                    "hours": float(result.get("hours", 4.0)),
                    "ot_type": result.get("ot_type", "Day Overtime (1.25x)"),
                    "est_payout_omr": float(result.get("est_payout", 0.0)),
                    "reason": result.get("reason", final_prompt),
                    "status": "Pending HR Review",
                }
                shared_store.setdefault("emp_ot_requests", []).insert(0, new_req)
                log_agent_action(f"Employee {active_emp_id} submitted {new_req['req_id']} ({new_req['hours']}h, Bonus: OMR {new_req['est_payout_omr']:,.2f}) to HR queue.")
                st.write(f"3. Request {new_req['req_id']} queued for HR approval.")

            status.update(label="✅ Agent Execution Complete", state="complete", expanded=False)

        if result["intent"] == "compliance_blocked":
            st.error(result["reply"])
        else:
            st.markdown(result["reply"])

        if result["intent"] == "all_component_brief" and result.get("breakdown_df") is not None:
            st.dataframe(result["breakdown_df"], use_container_width=True, hide_index=True)
        elif result["intent"] == "employee_statement":
            render_employee_statement_card(result["emp_id"], unique_key=f"{context_chat_key}_{len(current_chat)}")
        elif result["intent"] == "workforce_audit":
            render_workforce_audit_card()
        elif result["intent"] == "dispatch_ot" and shared_store.get("hr_ot_campaigns"):
            latest = shared_store["hr_ot_campaigns"][0]
            st.success(
                f"📡 **Active Campaign #{latest.get('id')}** | Target: **{latest.get('department')}** | Needed: **{latest.get('headcount_needed')} staff** | Hours: **{latest.get('hours')}h ({latest.get('ot_type')})**\n\n"
                f"💰 **Estimated Budget:** **OMR {float(latest.get('est_cost_omr', 0.0)):,.2f}** | **Accepted:** **{len(latest.get('accepted_by', []))}/{latest.get('headcount_needed')}** | **Confirmed Actual OT Cost:** **OMR {float(latest.get('actual_cost_omr', 0.0)):,.2f}**"
            )

    current_chat.append({
        "role": "assistant",
        "content": result["reply"],
        "action": result,
    })
