"""
Tests for LLM Configuration Loader
"""

import pytest
import os
from core.config.llm_config import (
    LLMConfig,
    LLMProvider,
    OpenAIConfig,
    GroqConfig,
    AnthropicConfig,
    EmbeddingConfig,
    KnowledgeAgentConfig,
    load_llm_config,
    get_llm_config,
    reset_llm_config
)


def test_default_config_loads_mock_provider():
    """Test that default configuration loads with mock provider."""
    # Reset singleton
    reset_llm_config()
    
    # Save original env
    original_provider = os.getenv("LLM_PROVIDER")
    
    try:
        # Set to mock
        os.environ["LLM_PROVIDER"] = "mock"
        
        config = load_llm_config()
        
        assert config.provider == LLMProvider.MOCK
        assert config.enable_fallback is True
        assert config.fallback_provider == LLMProvider.MOCK
        assert config.embedding.dimension == 384
        assert config.agent.rate_limit == 10
        
    finally:
        # Restore original
        if original_provider:
            os.environ["LLM_PROVIDER"] = original_provider
        reset_llm_config()


def test_embedding_config_defaults():
    """Test embedding configuration defaults."""
    config = EmbeddingConfig()
    
    assert config.model == "sentence-transformers/all-MiniLM-L6-v2"
    assert config.dimension == 384
    assert config.device == "cpu"
    assert config.batch_size == 32


def test_knowledge_agent_config_defaults():
    """Test knowledge agent configuration defaults."""
    config = KnowledgeAgentConfig()
    
    assert config.rate_limit == 10
    assert config.rate_period == 60
    assert config.threshold_semantic == 0.3
    assert config.threshold_keyword == 0.1
    assert config.threshold_hybrid_rrf == 0.01
    assert config.search_default_limit == 10
    assert config.search_max_limit == 50
    assert config.hybrid_search_rrf_k == 60


def test_openai_config_validation():
    """Test OpenAI config validation."""
    # Valid config
    config = OpenAIConfig(
        api_key="sk-test123",
        model="gpt-4",
        temperature=0.5,
        max_tokens=500
    )
    assert config.api_key == "sk-test123"
    
    # Invalid API key (doesn't start with sk-)
    with pytest.raises(ValueError, match="must start with 'sk-'"):
        OpenAIConfig(
            api_key="invalid-key",
            model="gpt-4"
        )


def test_groq_config_validation():
    """Test Groq config validation."""
    # Valid config
    config = GroqConfig(
        api_key="gsk_test123",
        model="llama-3.1-70b-versatile"
    )
    assert config.api_key == "gsk_test123"
    
    # Invalid API key (doesn't start with gsk_)
    with pytest.raises(ValueError, match="must start with 'gsk_'"):
        GroqConfig(
            api_key="invalid-key",
            model="llama-3.1-70b-versatile"
        )


def test_anthropic_config_validation():
    """Test Anthropic config validation."""
    # Valid config
    config = AnthropicConfig(
        api_key="sk-ant-test123",
        model="claude-3-5-sonnet-20241022"
    )
    assert config.api_key == "sk-ant-test123"
    
    # Invalid API key (doesn't start with sk-ant-)
    with pytest.raises(ValueError, match="must start with 'sk-ant-'"):
        AnthropicConfig(
            api_key="invalid-key",
            model="claude-3-5-sonnet-20241022"
        )


def test_llm_provider_enum():
    """Test LLM provider enum values."""
    assert LLMProvider.MOCK.value == "mock"
    assert LLMProvider.OPENAI.value == "openai"
    assert LLMProvider.GROQ.value == "groq"
    assert LLMProvider.ANTHROPIC.value == "anthropic"


def test_singleton_pattern(monkeypatch):
    """Test that get_llm_config returns same instance."""
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_key_for_singleton_test")
    reset_llm_config()

    config1 = get_llm_config()
    config2 = get_llm_config()

    assert config1 is config2  # Same object reference

    reset_llm_config()


def test_temperature_validation():
    """Test temperature parameter validation."""
    # OpenAI: 0-2
    config = OpenAIConfig(api_key="sk-test", temperature=1.5)
    assert config.temperature == 1.5
    
    with pytest.raises(ValueError):
        OpenAIConfig(api_key="sk-test", temperature=2.5)  # Too high
    
    # Anthropic: 0-1
    config = AnthropicConfig(api_key="sk-ant-test", temperature=0.8)
    assert config.temperature == 0.8
    
    with pytest.raises(ValueError):
        AnthropicConfig(api_key="sk-ant-test", temperature=1.5)  # Too high


def test_max_tokens_validation():
    """Test max_tokens parameter validation."""
    # Valid
    config = OpenAIConfig(api_key="sk-test", max_tokens=2000)
    assert config.max_tokens == 2000
    
    # Too low
    with pytest.raises(ValueError):
        OpenAIConfig(api_key="sk-test", max_tokens=0)
    
    # Too high (OpenAI max 4096)
    with pytest.raises(ValueError):
        OpenAIConfig(api_key="sk-test", max_tokens=5000)


def test_config_from_env_variables():
    """Test loading config from environment variables."""
    reset_llm_config()
    
    # Save original
    original_provider = os.getenv("LLM_PROVIDER")
    original_rate_limit = os.getenv("KNOWLEDGE_AGENT_RATE_LIMIT")
    
    try:
        # Set custom values
        os.environ["LLM_PROVIDER"] = "mock"
        os.environ["KNOWLEDGE_AGENT_RATE_LIMIT"] = "20"
        os.environ["THRESHOLD_SEMANTIC"] = "0.5"
        
        config = load_llm_config()
        
        assert config.provider == LLMProvider.MOCK
        assert config.agent.rate_limit == 20
        assert config.agent.threshold_semantic == 0.5
        
    finally:
        # Restore original
        if original_provider:
            os.environ["LLM_PROVIDER"] = original_provider
        if original_rate_limit:
            os.environ["KNOWLEDGE_AGENT_RATE_LIMIT"] = original_rate_limit
        reset_llm_config()
