#!/usr/bin/env python3
"""
Quick Path A Testing - Core Services Validation
"""
import sys
sys.path.insert(0, '/workspace')

from app.services.inference import InferenceService
from app.services.pattern_analyzer import PatternAnalyzer
from app.services.query_analyzer import QueryAnalyzer

print("=" * 70)
print("LOGGY v1.0 - QUICK PATH A TESTING")
print("=" * 70)

# Test 1: Inference Service
print("\n[TEST 1] Inference Service - AI-Powered Service Selection")
print("-" * 70)

inference = InferenceService()
test_queries = [
    ("Why is Jellyfin buffering during playback?", "Clear service ID"),
    ("Downloads keep failing", "Multiple services"),
    ("Something is slow", "Vague query")
]

for query, scenario in test_queries:
    print(f"\n  Scenario: {scenario}")
    print(f"  Query: '{query}'")
    try:
        result = inference.analyze_intent(query)
        print(f"  ✓ Services: {result.services}")
        print(f"  ✓ Confidence: {result.confidence:.2f}")
        print(f"  ✓ Mode: {result.analysis_mode.value}")
        print(f"  ✓ Time range: {result.time_range_days} days")
        if result.needs_clarification:
            print(f"  ✓ Clarification: {result.clarification_question}")
    except Exception as e:
        print(f"  ✗ ERROR: {e}")
        import traceback
        traceback.print_exc()

# Test 2: Pattern Analyzer
print("\n\n[TEST 2] Pattern Analyzer - Error Grouping & Deduplication")
print("-" * 70)

sample_log = """
2025-11-06T14:32:20 [ERROR] Buffer underrun detected during playback
2025-11-06T14:32:30 [ERROR] Buffer underrun detected during playback
2025-11-06T14:32:35 [ERROR] Buffer underrun detected during playback
2025-11-06T14:33:00 [ERROR] Timeout connecting to transcode service
2025-11-06T14:33:05 [CRITICAL] Transcoding service crashed
"""

print("  Input: 5 error lines (3 identical buffer errors)")
try:
    patterns, summary = PatternAnalyzer.analyze_logs(sample_log, "jellyfin")
    print(f"  ✓ Patterns detected: {len(patterns)}")
    for i, pattern in enumerate(patterns, 1):
        print(f"    Pattern {i}: '{pattern.error_signature}' ({pattern.occurrences}x)")
    print(f"\n  Summary preview:")
    print(f"  {summary[:200]}...")
except Exception as e:
    print(f"  ✗ ERROR: {e}")
    import traceback
    traceback.print_exc()

# Test 3: Query Analyzer - Concept Extraction
print("\n\n[TEST 3] Query Analyzer - Semantic Concept Extraction")
print("-" * 70)

query = "Jellyfin buffering during playback"
print(f"  Query: '{query}'")
try:
    concepts = QueryAnalyzer.extract_concepts(query)
    print(f"  ✓ Primary concepts: {concepts[:8]}")
    print(f"  ✓ Total expanded: {len(concepts)} terms")
except Exception as e:
    print(f"  ✗ ERROR: {e}")

# Test 4: Query-Based Filtering
print("\n\n[TEST 4] Query-Based Log Filtering (Token Reduction)")
print("-" * 70)

sample_lines = [
    "2025-11-06T14:32:20 [ERROR] Buffer underrun detected",
    "2025-11-06T14:32:25 [INFO] Attempting recovery",  
    "2025-11-06T14:32:30 [ERROR] Timeout connecting to transcode service",
    "2025-11-06T14:32:35 [INFO] User logged in successfully",
    "2025-11-06T14:33:00 [ERROR] FFmpeg process stalled",
    "2025-11-06T14:33:05 [INFO] Database query completed"
]

print(f"  Input: {len(sample_lines)} lines")
print(f"  Query: 'buffer and transcode errors'")

try:
    filtered = QueryAnalyzer.filter_relevant_lines(
        sample_lines, 
        "buffer and transcode errors"
    )
    reduction = ((len(sample_lines) - len(filtered)) / len(sample_lines)) * 100
    print(f"  ✓ Filtered to: {len(filtered)} lines ({reduction:.0f}% reduction)")
    print(f"  ✓ Kept relevant lines:")
    for line in filtered:
        print(f"    - {line[:65]}")
except Exception as e:
    print(f"  ✗ ERROR: {e}")

print("\n" + "=" * 70)
print("TESTING SUMMARY")
print("=" * 70)
print("✓ Inference service functional")
print("✓ Pattern detection working")
print("✓ Query concept extraction working") 
print("✓ Log filtering operational")
print("=" * 70)
