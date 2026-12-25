#!/usr/bin/env python3
"""Make a real structured-response request using DeskPilot's configured OpenAI provider."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app
from app.llm import LLMResponseError, LLMUnavailableError, create_provider


def main():
    app = create_app()
    model = app.config["LLM_MODEL"]
    try:
        result = create_provider(app).generate_structured(
            "Return only a JSON object with one boolean field named connected.",
            'Respond with {"connected": true}.',
        )
    except (LLMUnavailableError, LLMResponseError) as exc:
        print(f"OpenAI connectivity test failed for model {model}: {exc}", file=sys.stderr)
        return 1

    if result.get("connected") is not True:
        print(
            f"OpenAI responded using model {model}, but the structured response "
            f"did not match the test contract: {json.dumps(result, ensure_ascii=True)}",
            file=sys.stderr,
        )
        return 1

    print(
        f"OpenAI connectivity test succeeded using model {model}: "
        f"{json.dumps(result, ensure_ascii=True)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
