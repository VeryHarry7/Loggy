#!/usr/bin/env python3
"""Test the actual cost calculation in the running container"""
import sys
sys.path.insert(0, '/app')

from app.services.claude import ClaudeService
from app.config import settings

print("=== Settings Values ===")
print(f"Input token cost: ${settings.input_token_cost}/M")
print(f"Output token cost: ${settings.output_token_cost}/M")
print()

# Create a ClaudeService instance
claude = ClaudeService()

print("=== Test Cost Calculation ===")
# Test with the same values as message 24
input_tokens = 0
output_tokens = 66674
cache_creation = 0
cache_read = 0

result = claude.calculate_cost(
    input_tokens=input_tokens,
    output_tokens=output_tokens,
    cache_creation_input_tokens=cache_creation,
    cache_read_input_tokens=cache_read
)

print(f"Input: {input_tokens} tokens")
print(f"Output: {output_tokens} tokens")
print(f"Cache creation: {cache_creation} tokens")
print(f"Cache read: {cache_read} tokens")
print()
print(f"Calculated output_cost: ${result['output_cost']:.6f}")
print(f"Calculated total_cost: ${result['total_cost']:.6f}")
print()
print(f"Expected output_cost (@ $15/M): ${(output_tokens / 1_000_000) * 15:.6f}")
print(f"Stored in DB for message 24: $0.205482")
print()

# Calculate what the result would be if settings.output_token_cost was wrong
wrong_cost_at_3 = (output_tokens / 1_000_000) * 3
print(f"Cost if output_token_cost was $3/M: ${wrong_cost_at_3:.6f}")
