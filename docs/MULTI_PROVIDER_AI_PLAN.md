# Multi-Provider AI Support - Implementation Plan

**Created:** November 15, 2025
**Status:** Planned for v1.1
**Priority:** High - User requested before official release

## Executive Summary

Add support for multiple AI providers (Local AI, OpenAI, Gemini) to Loggy, with focus on local AI first (Ollama and compatible servers). Maintains the two-tier inference/analysis architecture with support for mixing providers (e.g., free local inference + quality cloud analysis).

## User Requirements

Based on discussion with user:

1. **Local AI Priority**: Start with Ollama support, expand to other local servers if requested
2. **Keep Inference Tier**: Even local models benefit from the inference/analysis separation
3. **Mixed Provider Support**: Allow Ollama for inference + Claude for analysis
4. **Model Discovery**: Use APIs to discover available models dynamically
5. **Cost Display**: Show "Free (Local)" for local models
6. **User Control**: Dropdowns for model selection in settings
7. **Release Strategy**: Local AI support before v1.0 release, other providers later

## Current Architecture Analysis

### Two-Tier AI System
- **Inference Layer**: Claude Haiku ($1/M tokens) - determines which services to load
- **Analysis Layer**: Claude Sonnet ($3/M tokens) - performs main log analysis

### Key Integration Points
- `app/services/claude.py` - ClaudeService class
- `app/services/inference.py` - InferenceService class
- `app/config.py` - API keys and model configuration
- `app/services/settings.py` - Settings management
- `templates/settings.html` - AI Provider tab (placeholder exists)

### Database Schema
- Settings table stores API keys and configuration
- Message table tracks tokens (input, output, cache_creation, cache_read)
- Cost stored per message

## Provider Research

### Ollama
- **API**: REST at `http://localhost:11434`
- **Model Discovery**: `GET /api/tags` returns model list with metadata
- **Context Window**: Configurable via `num_ctx` parameter
- **Limitations**: No capability reporting, manual context config

### LocalAI (OpenAI-Compatible)
- **API**: OpenAI-compatible at `http://localhost:8080`
- **Model Discovery**: `GET /v1/models` (same as OpenAI)
- **Benefits**: Drop-in OpenAI replacement
- **Multi-modal**: Supports text, image, audio

### Other Local Options
- **llama.cpp server**: Maximum performance, minimal API
- **text-generation-webui**: Gradio-based with API
- **LM Studio**: User-friendly but limited API

## Implementation Plan

### Phase 1: Provider Abstraction (3 days)

Create provider abstraction without breaking existing Claude functionality.

**New Files:**
```
/app/services/providers/
├── base.py              # AIProvider abstract class
├── provider_factory.py  # Factory pattern
├── claude_provider.py   # Refactored existing
└── local_provider.py    # Generic local AI
```

**Base Provider Interface:**
```python
class AIProvider(ABC):
    @abstractmethod
    async def send_message(self, messages, model, max_tokens) -> ProviderResponse

    @abstractmethod
    def calculate_cost(self, input_tokens, output_tokens) -> float

    @abstractmethod
    async def discover_models(self) -> List[ModelInfo]

    @abstractmethod
    async def validate_connection(self) -> bool
```

### Phase 2: Local AI Implementation (4 days)

**LocalAIProvider Features:**
- Auto-detect server type (Ollama vs OpenAI-compatible)
- Model discovery with size-based role recommendations
- Zero cost calculation ("Free (Local)")
- Performance metrics (tokens/second)

**Model Discovery:**
```python
async def discover_ollama_models(base_url):
    response = await client.get(f"{base_url}/api/tags")
    models = []
    for model in response.json()["models"]:
        models.append({
            "id": model["name"],
            "parameter_size": model["details"]["parameter_size"],
            "quantization": model["details"]["quantization_level"],
            "recommended_role": suggest_role_by_size(model),
            "cost": 0.0
        })
    return models
```

### Phase 3: Mixed Provider UI (3 days)

**Settings UI Mockup:**
```
┌─────────────────────────────────────────┐
│ AI Provider Configuration                │
├─────────────────────────────────────────┤
│                                          │
│ ANALYSIS (Main Chat)                     │
│ Provider: [Claude ▼]                     │
│ Model:    [Sonnet 4.5 ▼] ~$0.02/query   │
│                                          │
│ INFERENCE (Service Selection)            │
│ [✓] Use different provider               │
│ Provider: [Local AI ▼]                   │
│ Endpoint: [http://localhost:11434]       │
│ Model:    [gemma2:2b ▼] Free (Local)    │
│ [Discover Models] [Test Connection]      │
│                                          │
│ Total Cost: ~$0.02/query                 │
│ (Saving $0.0002 on inference)           │
└─────────────────────────────────────────┘
```

### Phase 4: Cost & Performance (2 days)

**Local AI Metrics:**
- Track inference time
- Calculate tokens/second
- Display: "Free (Local) - 2.3s inference"

**Mixed Provider Cost:**
```
Cost Breakdown:
- Inference (gemma2:2b): Free - 1.2s
- Analysis (Claude): $0.023
- Total: $0.023 (saved $0.0002)
```

### Phase 5: Testing & Polish (2 days)

**Test Scenarios:**
1. Pure Claude (backward compatibility)
2. Pure Local (both tiers local)
3. Mixed (local inference + cloud analysis)
4. Model discovery with various servers
5. Offline handling

## Database Schema Changes

**New Settings:**
```sql
-- Provider configuration
INSERT INTO settings (key, value, category, data_type) VALUES
('analysis_provider', 'claude', 'ai', 'string'),
('analysis_model', 'claude-sonnet-4-5', 'ai', 'string'),
('inference_provider', 'claude', 'ai', 'string'),
('inference_model', 'claude-haiku-3-5', 'ai', 'string'),
('local_ai_endpoint', 'http://localhost:11434', 'ai', 'string'),
('local_ai_type', 'auto', 'ai', 'string'),
('enable_mixed_providers', 'false', 'ai', 'boolean');
```

## Model Recommendations

### For Local Inference (Fast)
- **gemma2:2b** - 50-100 tokens/sec on CPU, 8K context
- **phi-3-mini** - Better reasoning, 4K context
- **qwen2.5:3b** - Good balance

### For Local Analysis (Quality)
- **llama3.1:70b** - Near GPT-4, needs GPU
- **mixtral:8x7b** - Excellent, 32K context
- **llama3.1:8b** - Good compromise for CPU

### Single Model Scenario
If user only has one model:
- Use for both roles
- Show performance warning
- Suggest adding smaller model for inference

## Implementation Strategy

### Backend Changes

**1. Provider Factory:**
```python
def get_provider(provider_type: str, config: dict) -> AIProvider:
    if provider_type == "claude":
        return ClaudeProvider(config["api_key"])
    elif provider_type == "local":
        return LocalAIProvider(config["endpoint"])
    elif provider_type == "openai":
        return OpenAIProvider(config["api_key"])
    else:
        raise ValueError(f"Unknown provider: {provider_type}")
```

**2. Update Routes:**
```python
# html_routes.py - use provider factory
analysis_provider = get_provider(
    settings.get("analysis_provider"),
    settings.get_provider_config("analysis")
)

inference_provider = get_provider(
    settings.get("inference_provider"),
    settings.get_provider_config("inference")
)
```

### UI Components

**Provider Card Component:**
```html
<div class="provider-card">
    <h3>{{ provider.name }}</h3>
    <div class="status">
        {% if provider.configured %}
            ✓ Connected - {{ provider.model_count }} models
        {% else %}
            ✗ Not configured
        {% endif %}
    </div>
    <button hx-get="/settings/provider/{{ provider.id }}/configure">
        Configure
    </button>
</div>
```

**Model Selector Component:**
```html
<select name="model"
        hx-get="/settings/models/{{ provider.id }}"
        hx-trigger="load"
        hx-target="this">
    <option>Loading models...</option>
</select>
```

## API Endpoints

**New Endpoints Needed:**
```python
# Provider management
GET  /api/providers                    # List available providers
GET  /api/providers/{id}/models        # Discover models
POST /api/providers/{id}/test          # Test connection
POST /api/providers/{id}/configure     # Save configuration

# Settings
GET  /api/settings/ai-providers        # Get current config
POST /api/settings/ai-providers        # Update config
POST /api/settings/discover-models     # Discover for provider
```

## Migration Path

### For Existing Users
1. Detect existing `anthropic_api_key`
2. Set `analysis_provider = 'claude'`
3. Set `inference_provider = 'claude'`
4. No breaking changes

### For New Users
1. Show provider selection wizard
2. Recommend hybrid setup (local + cloud)
3. Guide through configuration

## Testing Strategy

### Unit Tests
```python
test_local_provider.py       # LocalAIProvider implementation
test_provider_factory.py     # Factory pattern
test_mixed_providers.py      # Mixed provider scenarios
test_model_discovery.py      # Discovery service
```

### Integration Tests
- Full conversation with local AI
- Mixed provider conversation
- Provider switching
- Model discovery
- Offline handling

### Manual Testing Checklist
- [ ] Backward compatibility with Claude
- [ ] Ollama model discovery
- [ ] LocalAI detection
- [ ] Mixed provider cost calculation
- [ ] Single model handling
- [ ] Offline graceful failure
- [ ] UI model dropdowns
- [ ] Setup wizard flow

## Performance Considerations

### Inference Speed Comparison
| Provider | Model | Speed | Cost |
|----------|-------|-------|------|
| Claude Haiku | 3.5 | ~500ms | $0.0001 |
| Local gemma2 | 2b | ~2s (CPU) | Free |
| Local phi-3 | mini | ~3s (CPU) | Free |

### Analysis Speed Comparison
| Provider | Model | Speed | Cost |
|----------|-------|-------|------|
| Claude Sonnet | 4.5 | 2-5s | $0.02 |
| Local llama3.1 | 70b | 10-30s (GPU) | Free |
| Local llama3.1 | 8b | 5-15s (CPU) | Free |

## Documentation Needed

### User Guides
1. **Local AI Setup Guide**
   - Installing Ollama
   - Downloading models
   - Configuration in Loggy

2. **Provider Comparison**
   - Feature matrix
   - Cost comparison
   - Performance benchmarks

3. **Mixed Provider Guide**
   - When to use mixed
   - Configuration examples
   - Cost optimization

### Developer Docs
1. **Adding New Providers**
   - Provider interface
   - Required methods
   - Testing requirements

2. **Model Discovery**
   - API specifications
   - Metadata format
   - Caching strategy

## Release Plan

### v1.1 - Local AI Release (Target: 2-3 weeks)
- **Week 1**: Provider abstraction + Local AI core
- **Week 2**: Model discovery + UI
- **Week 3**: Testing + documentation
- **Features**: Ollama support, mixed providers, model discovery

### v1.2 - Additional Providers (Future)
- OpenAI (ChatGPT) support
- Google Gemini support
- Anthropic Claude updates
- Provider comparison dashboard

## Risk Assessment

### Technical Risks
| Risk | Impact | Mitigation |
|------|--------|------------|
| Breaking Claude | High | Extensive backward compatibility testing |
| Slow local models | Medium | Clear performance expectations in UI |
| Complex UI | Medium | Wizard for beginners, advanced for experts |

### User Experience Risks
| Risk | Impact | Mitigation |
|------|--------|------------|
| Configuration complexity | High | Setup wizard, good defaults |
| Model selection confusion | Medium | Recommendations based on size |
| Cost misunderstanding | Low | Clear cost breakdowns |

## Success Metrics

1. **Adoption**: % of users configuring local AI
2. **Cost Savings**: Average $ saved per user
3. **Performance**: Average response time by provider
4. **Reliability**: Provider failure rate
5. **User Satisfaction**: Settings ease of use

## Future Enhancements

### Phase 2 Features (v1.2+)
1. **Provider Fallback**: Auto-switch if primary fails
2. **Model Caching**: Cache discovered models
3. **Performance Profiling**: Track model performance over time
4. **Cost Reports**: Monthly cost breakdowns
5. **Model Recommendations**: ML-based model selection

### Long-term Vision
1. **Multi-model Ensemble**: Use multiple models for better results
2. **Custom Providers**: User-defined provider plugins
3. **Model Fine-tuning**: Custom models for log analysis
4. **Federated Learning**: Learn from all users (privacy-preserved)

## Decision Log

1. **Local First**: User wants local AI before v1.0 release
2. **Keep Inference**: Time/processing still matters for local
3. **Mixed Providers**: Ollama inference + Claude analysis supported
4. **Model Discovery**: Dynamic via API preferred over hardcoding
5. **Cost Display**: "Free (Local)" for local models
6. **Release Strategy**: Local AI as single release, then other providers

---

**Next Steps**:
1. Review this plan when ready to implement
2. Start with Phase 1 (Provider Abstraction)
3. Target 2-3 weeks for Local AI support
4. Test extensively before v1.0 release