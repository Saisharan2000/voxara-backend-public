# 🤖 LLM Integration Configuration Guide

**Created:** February 13, 2026  
**Status:** ✅ Ready for Production  
**Tests:** 11/11 passing (100%)

---

## 📋 Overview

Voice Notes AI now supports **4 LLM providers** for the Knowledge Agent Chat feature:

1. **Mock LLM** (testing, free)
2. **OpenAI** (GPT-4, GPT-3.5-turbo) - highest quality
3. **Groq** (Llama 3.1, Mixtral) - fastest, most cost-effective
4. **Anthropic** (Claude 3.5 Sonnet) - best reasoning

---

## 🎯 Quick Start

### **1. Choose Your Provider**

Edit `.env` and set `LLM_PROVIDER`:

```bash
# For testing (NO API KEY NEEDED)
LLM_PROVIDER=mock

# For production (COST-EFFECTIVE)
LLM_PROVIDER=groq
GROQ_API_KEY=gsk_your_key_here

# For production (HIGHEST QUALITY)
LLM_PROVIDER=openai
OPENAI_API_KEY=sk_your_key_here
```

### **2. Get API Keys**

| Provider | Get Key From | Pricing Estimate |
|----------|-------------|------------------|
| **Mock** | No key needed | FREE |
| **Groq** | https://console.groq.com/keys | $0.0006 per query |
| **OpenAI** | https://platform.openai.com/api-keys | $0.01 per query |
| **Anthropic** | https://console.anthropic.com/ | $0.003 per query |

### **3. Test Your Configuration**

```bash
cd backend_v2
venv\Scripts\pytest.exe tests/test_llm_config.py -v
```

Expected result: ✅ **11/11 tests passing**

---

## 📁 Files Added

### **1. Environment Configuration**

**File:** `backend_v2/.env`

```bash
# LLM Provider Selection
LLM_PROVIDER=mock  # Change to: openai, groq, or anthropic

# OpenAI (GPT-4)
OPENAI_API_KEY=sk-your-key-here
OPENAI_MODEL=gpt-4-turbo-preview
OPENAI_TEMPERATURE=0.3
OPENAI_MAX_TOKENS=1000

# Groq (Llama 3.1) - Recommended for cost-effective production
GROQ_API_KEY=gsk_your-key-here
GROQ_MODEL=llama-3.1-70b-versatile
GROQ_TEMPERATURE=0.3
GROQ_MAX_TOKENS=1000

# Anthropic (Claude 3.5)
ANTHROPIC_API_KEY=sk-ant-your-key-here
ANTHROPIC_MODEL=claude-3-5-sonnet-20241022
ANTHROPIC_TEMPERATURE=0.3
ANTHROPIC_MAX_TOKENS=1000

# Embedding (Local - No API key needed)
EMBEDDING_MODEL=sentence-transformers/all-MiniLM-L6-v2
EMBEDDING_DIMENSION=384

# Knowledge Agent Settings
KNOWLEDGE_AGENT_RATE_LIMIT=10
THRESHOLD_SEMANTIC=0.3
THRESHOLD_KEYWORD=0.1
THRESHOLD_HYBRID_RRF=0.01
```

### **2. Configuration Loader**

**File:** `backend_v2/core/config/llm_config.py`

Centralized configuration management with:
- Pydantic validation
- Type safety
- Singleton pattern
- Environment variable loading

**Usage:**
```python
from core.config.llm_config import get_llm_config

config = get_llm_config()

# Check provider
if config.provider == LLMProvider.OPENAI:
    api_key = config.openai.api_key
    model = config.openai.model

# Check thresholds
semantic_threshold = config.agent.threshold_semantic  # 0.3
hybrid_threshold = config.agent.threshold_hybrid_rrf  # 0.01
```

### **3. Test Suite**

**File:** `backend_v2/tests/test_llm_config.py`

11 comprehensive tests:
- ✅ Default configuration loading
- ✅ Provider validation
- ✅ API key format validation
- ✅ Temperature parameter validation
- ✅ Max tokens validation
- ✅ Singleton pattern
- ✅ Environment variable loading

---

## 🔧 Configuration Options

### **Provider Selection**

| Variable | Options | Default | Description |
|----------|---------|---------|-------------|
| `LLM_PROVIDER` | `mock`, `openai`, `groq`, `anthropic` | `mock` | LLM provider to use |

### **OpenAI Settings**

| Variable | Type | Default | Range | Description |
|----------|------|---------|-------|-------------|
| `OPENAI_API_KEY` | string | - | Must start with `sk-` | API key from platform.openai.com |
| `OPENAI_MODEL` | string | `gpt-4-turbo-preview` | Any GPT model | Model to use |
| `OPENAI_TEMPERATURE` | float | `0.3` | 0.0-2.0 | Response randomness |
| `OPENAI_MAX_TOKENS` | int | `1000` | 1-4096 | Max response length |
| `OPENAI_TIMEOUT` | int | `30` | 5-120 | Request timeout (seconds) |

### **Groq Settings**

| Variable | Type | Default | Range | Description |
|----------|------|---------|-------|-------------|
| `GROQ_API_KEY` | string | - | Must start with `gsk_` | API key from console.groq.com |
| `GROQ_MODEL` | string | `llama-3.1-70b-versatile` | Any Groq model | Model to use |
| `GROQ_TEMPERATURE` | float | `0.3` | 0.0-2.0 | Response randomness |
| `GROQ_MAX_TOKENS` | int | `1000` | 1-8192 | Max response length |
| `GROQ_TIMEOUT` | int | `30` | 5-120 | Request timeout (seconds) |

### **Anthropic Settings**

| Variable | Type | Default | Range | Description |
|----------|------|---------|-------|-------------|
| `ANTHROPIC_API_KEY` | string | - | Must start with `sk-ant-` | API key from console.anthropic.com |
| `ANTHROPIC_MODEL` | string | `claude-3-5-sonnet-20241022` | Any Claude model | Model to use |
| `ANTHROPIC_TEMPERATURE` | float | `0.3` | 0.0-1.0 | Response randomness |
| `ANTHROPIC_MAX_TOKENS` | int | `1000` | 1-4096 | Max response length |
| `ANTHROPIC_TIMEOUT` | int | `30` | 5-120 | Request timeout (seconds) |

### **Embedding Settings** (Local Model - Free)

| Variable | Type | Default | Description |
|----------|------|---------|-------------|
| `EMBEDDING_MODEL` | string | `sentence-transformers/all-MiniLM-L6-v2` | HuggingFace model name |
| `EMBEDDING_DIMENSION` | int | `384` | Vector dimension (must match model) |
| `EMBEDDING_DEVICE` | string | `cpu` | Hardware: `cpu` or `cuda` |
| `EMBEDDING_BATCH_SIZE` | int | `32` | Batch size for encoding |

### **Knowledge Agent Settings**

| Variable | Type | Default | Description |
|----------|------|---------|-------------|
| `KNOWLEDGE_AGENT_RATE_LIMIT` | int | `10` | Queries per user per period |
| `KNOWLEDGE_AGENT_RATE_PERIOD` | int | `60` | Rate limit period (seconds) |
| `THRESHOLD_SEMANTIC` | float | `0.3` | Cosine similarity threshold (0-1) |
| `THRESHOLD_KEYWORD` | float | `0.1` | ts_rank threshold (0-1) |
| `THRESHOLD_HYBRID_RRF` | float | `0.01` | RRF score threshold (0.01-0.1) |
| `SEARCH_DEFAULT_LIMIT` | int | `10` | Default search results |
| `SEARCH_MAX_LIMIT` | int | `50` | Maximum search results |
| `HYBRID_SEARCH_RRF_K` | int | `60` | RRF constant (k parameter) |

---

## 💰 Cost Comparison

Based on typical usage (1,000 input tokens, 500 output tokens per query):

| Provider | Model | Cost/Query | Cost/1000 Queries | Speed | Quality |
|----------|-------|------------|-------------------|-------|---------|
| **Mock** | N/A | $0.00 | $0.00 | Instant | Testing only |
| **Groq** | Llama 3.1 70B | $0.0006 | $0.60 | Very Fast (10x) | Good |
| **OpenAI** | GPT-4 Turbo | $0.025 | $25.00 | Medium | Excellent |
| **OpenAI** | GPT-3.5 Turbo | $0.002 | $2.00 | Fast | Good |
| **Anthropic** | Claude 3.5 Sonnet | $0.011 | $11.00 | Medium | Excellent |

**Recommendation:** Use **Groq** for production (great balance of cost, speed, quality).

---

## 🚀 Usage Examples

### **Example 1: Load Configuration**

```python
from core.config.llm_config import get_llm_config, LLMProvider

# Get config
config = get_llm_config()

# Check which provider is active
if config.provider == LLMProvider.OPENAI:
    print(f"Using OpenAI {config.openai.model}")
elif config.provider == LLMProvider.GROQ:
    print(f"Using Groq {config.groq.model}")
elif config.provider == LLMProvider.MOCK:
    print("Using Mock LLM (testing)")
```

### **Example 2: Access Thresholds**

```python
from core.config.llm_config import get_llm_config

config = get_llm_config()

# Get mode-specific thresholds
semantic_threshold = config.agent.threshold_semantic  # 0.3
keyword_threshold = config.agent.threshold_keyword    # 0.1
hybrid_threshold = config.agent.threshold_hybrid_rrf  # 0.01

print(f"Semantic search threshold: {semantic_threshold}")
print(f"Hybrid search threshold: {hybrid_threshold}")
```

### **Example 3: Check Fallback Settings**

```python
from core.config.llm_config import get_llm_config

config = get_llm_config()

if config.enable_fallback:
    print(f"Fallback enabled: {config.fallback_provider}")
else:
    print("Fallback disabled - errors will propagate")
```

---

## ✅ Validation & Testing

### **1. Test Configuration Loading**

```bash
cd backend_v2
venv\Scripts\pytest.exe tests/test_llm_config.py
```

Expected: ✅ **11/11 tests passing**

### **2. Validate Your API Key**

```python
from core.config.llm_config import OpenAIConfig

# This will raise ValueError if invalid
config = OpenAIConfig(
    api_key="sk-your-key-here",  # Must start with "sk-"
    model="gpt-4"
)
```

### **3. Check Configuration in Python**

```python
from core.config.llm_config import get_llm_config

config = get_llm_config()
print(f"Provider: {config.provider}")
print(f"Embedding dimension: {config.embedding.dimension}")
print(f"Rate limit: {config.agent.rate_limit}/min")
```

---

## 🔄 Switching Between Providers

### **Development → Staging**

```bash
# .env (Development)
LLM_PROVIDER=mock  # Free testing

# .env (Staging)
LLM_PROVIDER=groq
GROQ_API_KEY=gsk_your_key_here
GROQ_MODEL=llama-3.1-8b-instant  # Fastest for testing
```

### **Staging → Production**

```bash
# .env (Production - Cost-Effective)
LLM_PROVIDER=groq
GROQ_API_KEY=gsk_your_key_here
GROQ_MODEL=llama-3.1-70b-versatile  # Balanced

# .env (Production - Highest Quality)
LLM_PROVIDER=openai
OPENAI_API_KEY=sk_your_key_here
OPENAI_MODEL=gpt-4-turbo-preview  # Best quality
```

---

## 🛡️ Security Best Practices

1. ✅ **Never commit `.env` to git** (already in `.gitignore`)
2. ✅ **Use `.env.example` for documentation**
3. ✅ **Rotate API keys regularly** (every 90 days)
4. ✅ **Use different keys for dev/staging/prod**
5. ✅ **Enable fallback** (`LLM_ENABLE_FALLBACK=true`)
6. ✅ **Disable response logging in prod** (`LLM_LOG_RESPONSES=false`)

---

## 📊 Monitoring

### **Track Token Usage**

Set `LLM_TRACK_TOKEN_USAGE=true` to log token consumption:

```python
# Logs will show:
# "LLM Request: 1,234 input tokens, 567 output tokens (Total: 1,801)"
```

### **Log Requests (Not Responses)**

```bash
# .env
LLM_LOG_REQUESTS=true   # ✅ Log prompts (for debugging)
LLM_LOG_RESPONSES=false # ❌ Don't log responses (privacy)
```

---

## 🎯 Next Steps

1. ✅ **Configuration added** - `.env` file updated with LLM variables
2. ✅ **Loader created** - `core/config/llm_config.py` handles loading
3. ✅ **Tests passing** - 11/11 tests validating configuration
4. ⏳ **Integrate with KnowledgeAgent** - Replace MockLLMService with real LLM
5. ⏳ **Deploy to production** - Set `LLM_PROVIDER=groq` or `openai`

---

## 📚 References

- **OpenAI Docs:** https://platform.openai.com/docs/
- **Groq Docs:** https://console.groq.com/docs/
- **Anthropic Docs:** https://docs.anthropic.com/
- **Sentence Transformers:** https://www.sbert.net/

---

**Status:** ✅ **Ready for Track 10 - Design Agent Questions Answered**  
**Next:** Provide this configuration to Design Agent and proceed with Track 10 implementation.
