"""Shared construction of baseline and memory-enabled Terminus2 agents."""

import logging
from pathlib import Path

from .config import MemoryConfig, ModelConfig
from .model_registry import get_model_info_override

logger = logging.getLogger(__name__)


def create_action_agent(
    action_config: ModelConfig,
    memory_config: MemoryConfig,
    logs_dir: Path,
):
    """Create the action agent used by both TerminalBench and KW runners."""
    common_kwargs = {
        "logs_dir": logs_dir,
        "model_name": action_config.model_name,
        "api_base": action_config.api_base,
        "api_key": action_config.api_key,
        "request_timeout_sec": action_config.request_timeout_sec,
        "parser_name": action_config.parser_name,
        "max_turns": action_config.max_turns,
        "temperature": action_config.temperature,
        "enable_summarize": action_config.enable_summarize,
        "record_terminal_session": action_config.record_terminal_session,
        "truncation_pairs": action_config.truncation_pairs,
        "model_info": get_model_info_override(action_config.model_name),
    }

    if not memory_config.enabled:
        from harbor.agents.terminus_2.terminus_2 import Terminus2

        logger.info("Creating baseline Terminus2 agent")
        return Terminus2(**common_kwargs)

    from .memory_enabled_agent import MemoryEnabledTerminus2

    logger.info("Creating memory-enabled Terminus2 agent")
    return MemoryEnabledTerminus2(
        **common_kwargs,
        memory_model_name=memory_config.model_name,
        memory_model_info=get_model_info_override(memory_config.model_name),
        memory_api_base=memory_config.api_base,
        memory_api_key=memory_config.api_key,
        memory_request_timeout_sec=memory_config.request_timeout_sec,
        memory_temperature=memory_config.temperature,
        memory_max_thinking_tokens=memory_config.max_thinking_tokens,
        memory_keep_thinking=memory_config.keep_thinking,
        trigger_interval=memory_config.trigger_interval,
        trigger_on_first_step=memory_config.trigger_on_first_step,
        sliding_window_size=memory_config.sliding_window_size,
        reset_status_on_episode=memory_config.reset_status_on_episode,
        reset_knowledge_on_episode=memory_config.reset_knowledge_on_episode,
        reset_procedural_on_episode=memory_config.reset_procedural_on_episode,
        injection_method=memory_config.injection_method,
        memory_use_structured_tools=memory_config.use_structured_tools,
    )
