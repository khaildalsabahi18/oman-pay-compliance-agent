def parse_agent_command(prompt_text, active_role, active_emp_id):
    text = prompt_text.strip()
    low = text.lower()

    emp_match = re.search(r'\b(?:emp\s*)?(20\d|21\d|220)\b', low)
    default_emp = str(df.iloc[0]["EmpID"]).upper()
    if active_role == "Employee":
        extracted_emp = active_emp_id
    else:
        extracted_emp = f"EMP{emp_match.group(1)}" if emp_match else default_emp

    all_scope_keywords = [
        "all", "every", "everyone", "employees", "staff", "workforce", "company",
        "كل", "الكل", "الجميع", "الموظفين", "موظفي", "الشركة"
    ]
    wants_all_employees = (active_role == "HR") and (emp_match is None) and any(
        re.search(rf'(?<!\w){re.escape(k)}(?!\w)', low) if k.isascii() else (k in low)
        for k in all_scope_keywords
    )

    # 1. Single or all-employee benefit / allowance brief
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
            re.search(rf'\b{re.escape(k)}\b', low) if k.isascii() else (k in low)
            for k in kw_list
        )
        if matched_comp and not any(x in low for x in ["full statement", "all rewards", "12 month", "12-month", "annual total rewards", "كشف شامل"]):
            if wants_all_employees:
                summary_text, breakdown_df = build_all_employees_component_brief(comp_key)
                return {
                    "intent": "all_component_brief",
                    "component": comp_key,
                    "breakdown_df": breakdown_df,
                    "reply": summary_text
                }
            brief_text = build_component_brief(extracted_emp, comp_key)
            return {
                "intent": "component_brief",
                "emp_id": extracted_emp,
                "component": comp_key,
                "reply": brief_text
            }

    # 2. Full statement or workforce / annual total rewards audit (checked BEFORE overtime)
    statement_keywords = ["statement", "reward", "rewards", "salary", "pay", "كشف", "راتب", "رواتب", "مكافآت"]
    audit_keywords = ["audit", "budget", "company", "workforce", "department", "summary", "total cost", "highest", "average", "ميزانية", "الشركة", "الاقسام", "تدقيق", "ملخص"]

    has_statement_kw = any(
        re.search(rf'\b{re.escape(k)}\b', low) if k.isascii() else (k in low)
        for k in statement_keywords
    )
    has_audit_kw = any(
        re.search(rf'\b{re.escape(k)}\b', low) if k.isascii() else (k in low)
        for k in audit_keywords
    )

    if emp_match or (has_statement_kw and not wants_all_employees and active_role == "Employee"):
        return {
            "intent": "employee_statement",
            "emp_id": extracted_emp,
            "reply": f"Here is the full 12-month Total Rewards & Omani SPF Pension forecast for **{extracted_emp}**:"
        }

    if has_audit_kw or (has_statement_kw and wants_all_employees):
        if active_role == "Employee":
            return {
                "intent": "employee_statement",
                "emp_id": active_emp_id,
                "reply": f"🔒 **Role Privacy Guardrail:** Company-wide audits are restricted to HR Specialists. Here is your personal Total Rewards & SPF Pension statement (**{active_emp_id}**):"
            }
        return {
            "intent": "workforce_audit",
            "reply": "Here is the live organization-wide compensation budget and workforce compliance audit:"
        }

    # 3. Overtime dispatch / request (using word boundaries so 'ot' inside 'total' never matches)
    dept = "All Departments"
    if any(k in low for k in ["operat", "ops", "عمليات", "التشغيل"]):
        dept = "Operations"
    elif re.search(r'\b(it|tech)\b', low) or any(k in low for k in ["تقنية", "معلومات"]):
        dept = "IT"
    elif any(k in low for k in ["fin", "money", "account", "مالية", "محاسبة"]):
        dept = "Finance"
    elif any(k in low for k in ["logis", "supply", "لوجست", "امداد"]):
        dept = "Logistics"
    elif re.search(r'\bhr\b', low) and any(k in low for k in ["dept", "department", "قسم", "in hr", "for hr"]):
        dept = "HR"

    ot_type = "Night Overtime (1.50x)" if any(k in low for k in ["night", "evening", "1.5", "ليل", "مسائ"]) else "Day Overtime (1.25x)"

    headcount = 2
    hours = 4.0
    hc_match = re.search(r'(\d+)\s*(?:worker|workers|wnat|staff|emp|employee|employees|people|guys|person|عمال|عامل|موظف|موظفين|اشخاص)', low)
    if hc_match:
        headcount = max(1, int(hc_match.group(1)))

    hr_match = re.search(r'(\d+(?:\.\d+)?)\s*(?:hour|hours|hrs|hr|h|ov|ot|ساعة|ساعات|ساعه)', low)
    if hr_match:
        hours = max(0.5, float(hr_match.group(1)))
    else:
        nums = re.findall(r'\b\d+(?:\.\d+)?\b', low)
        filtered_nums = [float(n) for n in nums if not (201 <= float(n) <= 220)]
        if len(filtered_nums) >= 2:
            headcount = int(filtered_nums[0])
            hours = float(filtered_nums[1])
        elif len(filtered_nums) == 1:
            hours = float(filtered_nums[0])

    ot_pattern = r'\b(?:ot|ov|overtime|over\s*time|extra\s*(?:time|shift|hours?)|workers?|wnat|dispatch)\b|ساعات|اضافي|إضافي|اوفر|عمال|موظفين|محتاج|ابي|اريد'
    if re.search(ot_pattern, low):
        current_led = shared_store["approved_ot_ledger"].get(active_emp_id, {"day": 0.0, "night": 0.0})
        already_approved = current_led["day"] + current_led["night"]

        if hours <= 0 or hours > MAX_MONTHLY_OT_HOURS or (active_role == "Employee" and (already_approved + hours) > MAX_MONTHLY_OT_HOURS):
            return {
                "intent": "compliance_blocked",
                "hours": hours,
                "reply": (
                    f"⛔ **Oman Labour Law Compliance Block (Royal Decree 53/2023):**\n"
                    f"Your request for **{hours} overtime hours** exceeds the statutory maximum threshold (**4 hours/day** or **{MAX_MONTHLY_OT_HOURS:.0f} hours/month** cap; current approved December balance: **{already_approved:.1f} hrs**).\n\n"
                    f"Please submit a compliant request within the legal limit (e.g., **4 to 40 hours/month**)."
                )
            }

        if active_role == "Employee" and not re.search(r'\b(?:workers?|staff|dispatch)\b|عمال|موظفين', low):
            est_earnings = compute_emp_ot_payout(active_emp_id, hours, ot_type)
            return {
                "intent": "request_ot",
                "emp_id": active_emp_id,
                "department": dept,
                "headcount": 1,
                "hours": hours,
                "ot_type": ot_type,
                "est_payout": est_earnings,
                "reason": text,
                "reply": (
                    f"✅ **Compliance Verified & Request Submitted!**\n"
                    f"- **Requested Extra Time:** {hours} hrs ({ot_type})\n"
                    f"- **Your Expected Overtime Bonus:** **OMR {est_earnings:,.2f}** (calculated at `{1.50 if 'Night' in ot_type else 1.25}x` of your hourly base rate, credited to your **December** payroll upon HR approval)."
                )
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
                )
            }

    # 4. General workforce Q&A fallback
    top_emp = df.loc[df["BaseSalary_OMR"].idxmax()]
    avg_sal = df["BaseSalary_OMR"].mean()
    omani_cnt = (df["Nationality"].astype(str).str.lower() == "omani").sum()
    return {
        "intent": "general_qa",
        "reply": (
            f"I analyzed your query across our **{len(df)}-employee** workforce registry:\n"
            f"- **Average Monthly Base Salary:** OMR {avg_sal:,.2f}\n"
            f"- **Highest Base Earner:** {top_emp['Name']} ({top_emp['EmpID']}, {top_emp['Department']}) at OMR {top_emp['BaseSalary_OMR']:,.2f}/mo\n"
            f"- **Workforce Split:** {omani_cnt} Omani nationals (11% statutory SPF Pension) and {len(df) - omani_cnt} Expatriates (EOSG).\n\n"
            f"You can also ask me about **specific allowances** (e.g., *health insurance*, *SPF for all employees*), **dispatch overtime workers**, or **generate full 12-month statements**."
        )
    }
