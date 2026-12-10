import streamlit as st
import pandas as pd
import numpy as np
import json
import os
import re
from datetime import datetime

st.set_page_config(
    page_title="Autonomous HR Rewards & Extra-Time Agent",
    page_icon="🤖",
    layout="wide",
)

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
    else:
        df_clean["Age"] = pd.to_numeric(df_clean["Age"], errors="coerce").fillna(32).astype(int)

    if "YearsOfService" not in df_clean.columns:
        df_clean["YearsOfService"] = df_clean["Age"].apply(lambda a: max(1, int(a) - 24))
    else:
        df_clean["YearsOfService"] = pd.to_numeric(df_clean["YearsOfService"], errors="coerce").fillna(6).astype(int)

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
MAX_MONTHLY_OT_HOURS = 80.0    # Oman Labour Law cap (RD 53/2023): max 4h/day * 20 days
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
    hourly_rate = base_sal / 2
