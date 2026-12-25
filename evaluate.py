"""Small reproducible offline evaluation for routing behavior."""

from app.routing import classify_category, determine_priority, decide_route


CASES = [
    ("vpn-outage", "Five users receive certificate expired across the company VPN.", "VPN", "P1", "escalate_noc"),
    ("vpn-office", "VPN works with hotspot but times out on office Wi-Fi.", "VPN", "P3", "service_desk"),
    ("email-thunderbird", "Thunderbird cannot send email; Windows reports SMTP authentication timeout.", "Email", "P3", "service_desk"),
    ("software-access", "I need Jira software access for reporting and manager approval.", "Software", "P4", "human_approval"),
    ("printer", "Printer in the finance room is offline.", "OUT_OF_SCOPE", "P4", "out_of_scope"),
]


def evaluate_cases():
    rows = []
    for name, text, expected_category, expected_priority, expected_route in CASES:
        category = classify_category(text)
        priority = determine_priority(text, category)
        route = decide_route(category, priority, text)
        expected = {
            "category": expected_category,
            "priority": expected_priority,
            "route": expected_route,
        }
        actual = {"category": category, "priority": priority, "route": route}
        rows.append({
            "name": name,
            "expected": expected,
            "actual": actual,
            "passed": actual == expected,
        })

    total = len(CASES)
    metrics = {}
    for field in ("category", "priority", "route"):
        correct = sum(row["actual"][field] == row["expected"][field] for row in rows)
        metrics[field] = {"correct": correct, "total": total, "accuracy": correct / total if total else 0}
    return {"cases": rows, "metrics": metrics}


def run_evaluation():
    result = evaluate_cases()
    total = len(result["cases"])
    print("DeskPilot deterministic evaluation")
    for row in result["cases"]:
        actual = row["actual"]
        print(
            f"{row['name']}: category={actual['category']} "
            f"priority={actual['priority']} route={actual['route']} pass={row['passed']}"
        )
    for field, label in (("category", "Category"), ("priority", "Priority"), ("route", "Routing")):
        metric = result["metrics"][field]
        print(f"{label} accuracy: {metric['correct']}/{total} ({metric['accuracy']:.0%})")


if __name__ == "__main__":
    run_evaluation()
