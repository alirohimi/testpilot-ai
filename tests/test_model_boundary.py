import asyncio
from unittest.mock import Mock

from api import main


def test_model_receives_redacted_prompt(monkeypatch):
    client = Mock()
    client.chat.completions.create.return_value.choices = [
        Mock(message=Mock(content="{}"))
    ]
    monkeypatch.setenv("OPENAI_API_KEY", "fake")
    monkeypatch.setattr(main.TestPilotLLM, "_get_client", lambda self: client)
    request = main.FailureCheck(
        error_message="Timeout demo@example.test password=secret123",
        use_llm=True,
        include_scrubbed=False,
    )
    asyncio.run(main._analyze_failure(request, {"key_id": 1, "user_id": 2}, Mock()))
    messages = client.chat.completions.create.call_args.kwargs["messages"]
    prompt = messages[0]["content"]
    assert "Timeout" in prompt
    assert "demo@example.test" not in prompt
    assert "secret123" not in prompt
