from typing import Any, Callable

import llm
from llm.default_plugins.openai_models import Chat

DEEPSEEK_API_BASE = "https://api.deepseek.com"
PLUGIN_NAME = "meganote-deepseek"


class DeepSeekChat(Chat):
    needs_key = "deepseek"
    key_env_var = "DEEPSEEK_API_KEY"
    rate_limit_delay = 0


class DeepSeekPlugin:
    @llm.hookimpl
    def register_models(self, register: Callable[..., Any]) -> None:
        register(
            DeepSeekChat(
                "deepseek-flash",
                model_name="deepseek-flash",
                api_base=DEEPSEEK_API_BASE,
                vision=True,
                supports_schema=True,
            )
        )


def register_deepseek() -> None:
    if not llm.plugins.pm.has_plugin(PLUGIN_NAME):
        llm.plugins.pm.register(DeepSeekPlugin(), name=PLUGIN_NAME)
