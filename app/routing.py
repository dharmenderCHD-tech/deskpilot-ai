import re


CATEGORIES = ("VPN", "Email", "Software", "Out_OF_SCOPE", "Unknown")


def classify_category(text):
    value = text.lower()
    rules = (
        ("VPN", ("vpn", "wireguard", "globalprotect", "split tunnel")),
        ("Email", ("email", "outlook", "mailbox", "smtp", "thunderbird")),
        ("Software", (
            "software access", "application access", "jira access", "approve access",
            "install software", "license", "saas", "service now access",
        )),
    )
    if re.search(r"\b(printer|monitor|laptop|battery|hardware|account|password|lockout)\b", value):
        return "OUT_OF_SCOPE"
    for category, terms in rules:
        if any(term in value for term in terms):
            return category
    return "Unknown"


def determine_priority(text, category, service_status=None):
    value = text.lower()
    multiple_user_report = bool(re.search(r"\b(?:[2-9]|[1-9]\d+)\s+(?:users?|staff)\b", value))
    multiple_user_report = multiple_user_report or bool(re.search(
        r"\b(?:five|several|many|multiple|dozens|hundreds)\s+(?:users?|staff)\b",
        value,
    ))
    widespread_report = "across the company" in value or "company-wide" in value or "all users" in value
    status = service_status.get("status") if isinstance(service_status, dict) else None
    outage_status = status in {"outage", "degraded", "major_outage"}
    if category == "VPN" and (outage_status or widespread_report or multiple_user_report):
        return "P1"
    if any(term in value for term in ("security", "breach", "ransomware", "phishing", "stolen")):
        return "P1"
    if category in ("OUT_OF_SCOPE", "Unknown"):
        return "P4"
    if any(term in value for term in ("cannot work", "critical", "no access", "multiple users")):
        return "P2"
    if category in ("VPN", "Email"):
        return "P3"
    return "P4"


def extract_missing_information(text, category):
    value = text.lower()
    missing = []
    os_terms = ("windows", "macos", "ubuntu", "linux", "android", "ios")
    if category in ("VPN", "Email"):
        if not any(term in value for term in os_terms):
            missing.append("operating_system")
        if not re.search(r"\b(?:error|code|message|timeout|certificate|smtp|authentication|sign[- ]?in)\b", value):
            missing.append("error_details")
    if category == "Software":
        if not re.search(r"\b(jira|confluence|slack|teams|software|application|service)\b", value):
            missing.append("application_name")
        if not re.search(r"\bmanager|owner|approval|authorized|requester|role|purpose|job|business\b", value):
            missing.append("business_justification")
    if len(value.strip()) < 20:
        missing.append("business_impact")
    return missing


def extract_ticket_fields(text):
    value = text.lower()
    symptoms = []
    for phrase in (
        "cannot connect", "cannot send", "cannot receive", "times out",
        "timeout", "certificate expired", "authentication failed",
        "lockout", "printer offline", "application crash",
    ):
        if phrase in value:
            symptoms.append(phrase)

    platform = None
    for candidate in ("windows", "macos", "ubuntu", "linux", "android", "ios", "thunderbird"):
        if candidate in value:
            platform = candidate
            break

    error_details = None
    error_match = re.search(
        r"(?:error(?: code)?|code|message|timeout|certificate)[^.;,\n]{0,80}",
        text,
        flags=re.IGNORECASE,
    )
    if error_match:
        error_details = error_match.group(0).strip()

    business_impact = None
    impact_match = re.search(
        r"(?:cannot|can.t|unable|unavailable|blocks?|impacts?|affects?).{0,120}",
        text,
        flags=re.IGNORECASE,
    )
    if impact_match:
        business_impact = impact_match.group(0).strip()

    return {
        "symptoms": symptoms,
        "platform": platform,
        "error_details": error_details,
        "business_impact": business_impact,
    }


def decide_route(category, priority, text, service_status=None, missing_information=None):
    value = text.lower()
    if category == "OUT_OF_SCOPE":
        return "out_of_scope"
    if category == "Unknown":
        if missing_information or len(value.strip()) < 20 or re.search(
            r"\b(?:not working|doesn't work|does not work|it's not working)\b",
            value,
        ):
            return "request_details"
        return "out_of_scope"
    if category == "Software":
        return "human_approval"
    if any(term in value for term in ("breach", "ransomware", "phishing", "stolen")):
        return "security"
    status = service_status.get("status") if isinstance(service_status, dict) else None
    if category == "VPN" and priority == "P1":
        return "escalate_noc"
    if category == "VPN" and status in {"outage", "major_outage", "degraded"}:
        return "escalate_noc"
    if status is None:
        if missing_information:
            return "request_details"
        if category in ("VPN", "Email"):
            return "service_desk"
    if category == "VPN" and status not in {"operational", "healthy"}:
        return "request_details"
    if category == "Email" and status not in {"operational", "healthy"}:
        if status in {"outage", "major_outage", "degraded"}:
            return "escalate_noc"
        return "request_details"
    if missing_information:
        return "request_details"
    if any(term in value for term in ("which", "where", "error code", "exact", "how many")):
        return "request_details"
    if len(value.strip()) < 20:
        return "request_details"
    if category in ("VPN", "Email", "Account"):
        return "service_desk"
    return "self_service"
