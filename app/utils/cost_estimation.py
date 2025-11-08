"""
Cost estimation utilities for Loggy.
Provides standardized constants and methods for estimating Claude API costs.

These utilities are used across the codebase to ensure consistent cost estimation:
- Backend: app/api/html_routes.py (estimate_log_cost_from_inference)
- Frontend: templates/components/service_selector.html (JavaScript estimation)
- Analysis: analyze_costs.py (cost verification)
"""
from app.config import settings

# Pricing constants for Claude Sonnet 4.5 (from settings)
INPUT_TOKEN_COST_PER_MILLION = settings.input_token_cost  # $3 per million input tokens
OUTPUT_TOKEN_COST_PER_MILLION = settings.output_token_cost  # $15 per million output tokens

# Estimation constants
KB_TO_TOKENS_RATIO = 3  # Rough approximation: 1KB ≈ 3 tokens
INPUT_OUTPUT_SPLIT = 0.8  # Assume 80% input, 20% output for estimates

# Blended rate combining input and output costs with 80/20 split
# (0.8 * $3/M) + (0.2 * $15/M) = $2.4/M + $3/M = $5.4/M
BLENDED_COST_PER_MILLION = (
    (INPUT_OUTPUT_SPLIT * INPUT_TOKEN_COST_PER_MILLION) +
    ((1 - INPUT_OUTPUT_SPLIT) * OUTPUT_TOKEN_COST_PER_MILLION)
)


def estimate_cost_from_tokens(total_tokens: int) -> float:
    """
    Estimate cost based on total token count using 80/20 input/output split.

    Args:
        total_tokens: Total number of tokens

    Returns:
        Estimated cost in dollars
    """
    input_cost = (total_tokens * INPUT_OUTPUT_SPLIT / 1_000_000) * INPUT_TOKEN_COST_PER_MILLION
    output_cost = (total_tokens * (1 - INPUT_OUTPUT_SPLIT) / 1_000_000) * OUTPUT_TOKEN_COST_PER_MILLION
    return input_cost + output_cost


def estimate_cost_from_kb(size_kb: float) -> float:
    """
    Estimate cost based on data size in KB.

    Args:
        size_kb: Size in kilobytes

    Returns:
        Estimated cost in dollars
    """
    estimated_tokens = int(size_kb * KB_TO_TOKENS_RATIO)
    return estimate_cost_from_tokens(estimated_tokens)


def estimate_tokens_from_kb(size_kb: float) -> int:
    """
    Estimate token count from data size in KB.

    Args:
        size_kb: Size in kilobytes

    Returns:
        Estimated number of tokens
    """
    return int(size_kb * KB_TO_TOKENS_RATIO)
