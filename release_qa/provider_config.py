"""Shared explicit synthetic planner configuration; never calls a provider itself."""
import os

from .brief_planner import FixturePlanner, OpenAIPlanner

GROQ_ENDPOINT = 'https://api.groq.com/openai/v1'
GROQ_MODEL = 'openai/gpt-oss-20b'


class ProviderDisabled(Exception):
    pass


class ProviderUnavailable(Exception):
    pass


def build_planner(name):
    if name == 'fixture':
        return FixturePlanner()
    if name == 'groq':
        if os.getenv('TESTPILOT_ENABLE_GROQ_PLANNER') != '1':
            raise ProviderDisabled('Groq planner disabled')
        key = os.getenv('GROQ_API_KEY', '').strip()
        if not key:
            raise ProviderUnavailable('Groq planner unavailable')
        import httpx
        from openai import OpenAI
        client = OpenAI(api_key=key, base_url=GROQ_ENDPOINT, timeout=15,
                        max_retries=0, http_client=httpx.Client(trust_env=False, timeout=15))
        return OpenAIPlanner(client, GROQ_MODEL)
    if name == 'openai':
        if os.getenv('TESTPILOT_ENABLE_REAL_PLANNER') != '1':
            raise ProviderDisabled('Real planner disabled')
        model = os.getenv('TESTPILOT_PLANNER_MODEL', '').strip()
        if not model or not os.getenv('OPENAI_API_KEY'):
            raise ProviderUnavailable('Real planner unavailable')
        from openai import OpenAI
        return OpenAIPlanner(OpenAI(timeout=15, max_retries=0), model)
    raise ProviderUnavailable('Unknown planner')
