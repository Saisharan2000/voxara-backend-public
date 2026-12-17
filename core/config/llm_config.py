"""
LLM Configuration Loader

Centralized configuration management for LLM providers (OpenAI, Groq, Anthropic, Mock).
Track 43: Per-tier model routing for Lexi.
"""

import os
from enum import Enum
from typing import Optional, Literal, Tuple
from pydantic import BaseModel, Field, validator
from dotenv import load_dotenv

# Load environment variables
load_dotenv()


class LLMProvider(str, Enum):
    """Supported LLM providers."""
    MOCK = "mock"
    OPENAI = "openai"
    GROQ = "groq"
    ANTHROPIC = "anthropic"


class OpenAIConfig(BaseModel):
    """OpenAI API configuration."""
    api_key: str = Field(default="")
    model: str = Field(default="gpt-4-turbo-preview")
    temperature: float = Field(default=0.3, ge=0.0, le=2.0)
    max_tokens: int = Field(default=1000, ge=1, le=4096)
    timeout: int = Field(default=30, ge=5, le=120)
    
    @validator('api_key')
    def validate_api_key(cls, v, values):
        if not v or not v.startswith('sk-'):
            raise ValueError("OpenAI API key must start with 'sk-'")
        return v


class GroqConfig(BaseModel):
    """Groq API configuration."""
    api_key: str = Field(default="")
    model: str = Field(default="llama-3.3-70b-versatile")
    temperature: float = Field(default=0.3, ge=0.0, le=2.0)
    max_tokens: int = Field(default=1000, ge=1, le=8192)
    timeout: int = Field(default=30, ge=5, le=120)
    
    @validator('api_key')
    def validate_api_key(cls, v, values):
        if not v or not v.startswith('gsk_'):
            raise ValueError("Groq API key must start with 'gsk_'")
        return v


class AnthropicConfig(BaseModel):
    """Anthropic API configuration."""
    api_key: str = Field(default="")
    model: str = Field(default="claude-3-5-haiku-20241022")
    temperature: float = Field(default=0.3, ge=0.0, le=1.0)
    max_tokens: int = Field(default=1000, ge=1, le=4096)
    timeout: int = Field(default=30, ge=5, le=120)
    
    @validator('api_key')
    def validate_api_key(cls, v, values):
        if not v or not v.startswith('sk-ant-'):
            raise ValueError("Anthropic API key must start with 'sk-ant-'")
        return v


class EmbeddingConfig(BaseModel):
    """Embedding model configuration (sentence-transformers local)."""
    model: str = Field(default="sentence-transformers/all-MiniLM-L6-v2")
    dimension: int = Field(default=384)
    device: Literal["cpu", "cuda"] = Field(default="cpu")
    batch_size: int = Field(default=32, ge=1, le=128)


class KnowledgeAgentConfig(BaseModel):
    """Knowledge Agent configuration."""
    rate_limit: int = Field(default=10, ge=1, le=100)
    rate_period: int = Field(default=60, ge=10, le=3600)
    
    # Relevance thresholds
    threshold_semantic: float = Field(default=0.3, ge=0.0, le=1.0)
    threshold_keyword: float = Field(default=0.1, ge=0.0, le=1.0)
    threshold_hybrid_rrf: float = Field(default=0.01, ge=0.0, le=0.1)
    
    # Search settings
    search_default_limit: int = Field(default=10, ge=1, le=100)
    search_max_limit: int = Field(default=50, ge=1, le=200)
    hybrid_search_rrf_k: int = Field(default=60, ge=1, le=100)
    
    # Contradiction detection
    contradiction_similarity_threshold: float = Field(default=0.8, ge=0.5, le=1.0)
    contradiction_rpc_timeout: int = Field(default=10, ge=5, le=60)


class LLMConfig(BaseModel):
    """Complete LLM configuration."""
    provider: LLMProvider = Field(default=LLMProvider.MOCK)
    
    # Provider-specific configs
    openai: Optional[OpenAIConfig] = None
    groq: Optional[GroqConfig] = None
    anthropic: Optional[AnthropicConfig] = None
    
    # Embedding config
    embedding: EmbeddingConfig = Field(default_factory=EmbeddingConfig)
    
    # Knowledge Agent config
    agent: KnowledgeAgentConfig = Field(default_factory=KnowledgeAgentConfig)
    
    # Fallback settings
    enable_fallback: bool = Field(default=True)
    fallback_provider: LLMProvider = Field(default=LLMProvider.MOCK)
    
    # Monitoring settings
    log_requests: bool = Field(default=True)
    log_responses: bool = Field(default=False)
    track_token_usage: bool = Field(default=True)
    
    @validator('provider', pre=True)
    def validate_provider(cls, v):
        if isinstance(v, str):
            v = v.lower()
            if v not in [p.value for p in LLMProvider]:
                raise ValueError(f"Invalid LLM provider: {v}. Must be one of: {[p.value for p in LLMProvider]}")
            return LLMProvider(v)
        return v


def load_llm_config() -> LLMConfig:
    """
    Load LLM configuration from environment variables.
    
    Returns:
        LLMConfig instance with all settings loaded
        
    Raises:
        ValueError: If required configuration is missing or invalid
    """
    provider = LLMProvider(os.getenv("LLM_PROVIDER", "anthropic").lower())
    
    # Load provider-specific configs
    openai_config = None
    groq_config = None
    anthropic_config = None
    
    if provider == LLMProvider.OPENAI or os.getenv("OPENAI_API_KEY"):
        try:
            openai_config = OpenAIConfig(
                api_key=os.getenv("OPENAI_API_KEY", ""),
                model=os.getenv("OPENAI_MODEL", "gpt-4-turbo-preview"),
                temperature=float(os.getenv("OPENAI_TEMPERATURE", "0.3")),
                max_tokens=int(os.getenv("OPENAI_MAX_TOKENS", "1000")),
                timeout=int(os.getenv("OPENAI_TIMEOUT", "30"))
            )
        except ValueError as e:
            if provider == LLMProvider.OPENAI:
                raise ValueError(f"OpenAI configuration error: {e}")
    
    if provider == LLMProvider.GROQ or os.getenv("GROQ_API_KEY"):
        try:
            groq_config = GroqConfig(
                api_key=os.getenv("GROQ_API_KEY", ""),
                model=os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"),
                temperature=float(os.getenv("GROQ_TEMPERATURE", "0.3")),
                max_tokens=int(os.getenv("GROQ_MAX_TOKENS", "1000")),
                timeout=int(os.getenv("GROQ_TIMEOUT", "30"))
            )
        except ValueError as e:
            if provider == LLMProvider.GROQ:
                raise ValueError(f"Groq configuration error: {e}")
    
    if provider == LLMProvider.ANTHROPIC or os.getenv("ANTHROPIC_API_KEY"):
        try:
            anthropic_config = AnthropicConfig(
                api_key=os.getenv("ANTHROPIC_API_KEY", ""),
                model=os.getenv("ANTHROPIC_MODEL", "claude-3-5-haiku-20241022"),
                temperature=float(os.getenv("ANTHROPIC_TEMPERATURE", "0.3")),
                max_tokens=int(os.getenv("ANTHROPIC_MAX_TOKENS", "1000")),
                timeout=int(os.getenv("ANTHROPIC_TIMEOUT", "30"))
            )
        except ValueError as e:
            if provider == LLMProvider.ANTHROPIC:
                raise ValueError(f"Anthropic configuration error: {e}")
    
    # Load embedding config
    embedding_config = EmbeddingConfig(
        model=os.getenv("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2"),
        dimension=int(os.getenv("EMBEDDING_DIMENSION", "384")),
        device=os.getenv("EMBEDDING_DEVICE", "cpu"),
        batch_size=int(os.getenv("EMBEDDING_BATCH_SIZE", "32"))
    )
    
    # Load knowledge agent config
    agent_config = KnowledgeAgentConfig(
        rate_limit=int(os.getenv("KNOWLEDGE_AGENT_RATE_LIMIT", "10")),
        rate_period=int(os.getenv("KNOWLEDGE_AGENT_RATE_PERIOD", "60")),
        threshold_semantic=float(os.getenv("THRESHOLD_SEMANTIC", "0.3")),
        threshold_keyword=float(os.getenv("THRESHOLD_KEYWORD", "0.1")),
        threshold_hybrid_rrf=float(os.getenv("THRESHOLD_HYBRID_RRF", "0.01")),
        search_default_limit=int(os.getenv("SEARCH_DEFAULT_LIMIT", "10")),
        search_max_limit=int(os.getenv("SEARCH_MAX_LIMIT", "50")),
        hybrid_search_rrf_k=int(os.getenv("HYBRID_SEARCH_RRF_K", "60")),
        contradiction_similarity_threshold=float(os.getenv("CONTRADICTION_SIMILARITY_THRESHOLD", "0.8")),
        contradiction_rpc_timeout=int(os.getenv("CONTRADICTION_RPC_TIMEOUT", "10"))
    )
    
    # Create final config
    config = LLMConfig(
        provider=provider,
        openai=openai_config,
        groq=groq_config,
        anthropic=anthropic_config,
        embedding=embedding_config,
        agent=agent_config,
        enable_fallback=os.getenv("LLM_ENABLE_FALLBACK", "true").lower() == "true",
        fallback_provider=LLMProvider(os.getenv("LLM_FALLBACK_PROVIDER", "mock").lower()),
        log_requests=os.getenv("LLM_LOG_REQUESTS", "true").lower() == "true",
        log_responses=os.getenv("LLM_LOG_RESPONSES", "false").lower() == "true",
        track_token_usage=os.getenv("LLM_TRACK_TOKEN_USAGE", "true").lower() == "true"
    )
    
    return config


# Singleton instance
_llm_config: Optional[LLMConfig] = None


def get_llm_config() -> LLMConfig:
    """
    Get singleton LLM configuration instance.
    
    Returns:
        LLMConfig instance
    """
    global _llm_config
    if _llm_config is None:
        _llm_config = load_llm_config()
    return _llm_config


def reset_llm_config():
    """Reset singleton (useful for testing)."""
    global _llm_config
    _llm_config = None


# ---------------------------------------------------------------------------
# Track 43: Per-tier model routing for Lexi
# ---------------------------------------------------------------------------
# Lazy import to avoid circular dependency (PlanId → models → ...)
def get_model_routing() -> dict:
    """
    Return the plan → (provider, model) mapping for Lexi.

    None means no Lexi access (Free tier).
    """
    from api.entitlements.models import PlanId

    return {
        PlanId.FREE:             ("groq", "llama-3.3-70b-versatile"),  # CP2 free-for-all; eval may swap to a cheaper model (see lexi_model_analysis.md)
        PlanId.STUDENT:          ("groq", "llama-3.1-8b-instant"),
        PlanId.PROFESSIONAL:     ("groq", "llama-3.3-70b-versatile"),
        PlanId.POWER:            ("anthropic", "claude-haiku-4-5-20251001"),
        PlanId.POWER_UNLIMITED:  ("anthropic", "claude-haiku-4-5-20251001"),
    }
