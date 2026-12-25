import re
from app.runbooks import RUNBOOKS


def tokenize(text):
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def search_runbooks(query, category=None, limit=3):
    terms = tokenize(query)
    matches = []
    for runbook in RUNBOOKS:
        if category and runbook["category"].lower() != category.lower():
            continue
        haystack = tokenize(
            " ".join([runbook["title"], runbook["category"], " ".join(runbook["keywords"]), runbook["body"]])
        )
        exact_terms = terms & haystack
        title_terms = tokenize(runbook["title"]) & terms
        keyword_terms = set(runbook["keywords"]) & terms
        score = len(exact_terms) + (2 * len(title_terms)) + (2 * len(keyword_terms))
        if category and runbook["category"].lower() == category.lower():
            score += 1
        if score >= 3:
            matches.append((score, runbook))
    matches.sort(key=lambda item: item[0], reverse=True)
    return [
        {
            "id": runbook["id"],
            "title": runbook["title"],
            "category": runbook["category"],
            "excerpt": runbook["body"][:500],
        }
        for _, runbook in matches[:limit]
    ]
