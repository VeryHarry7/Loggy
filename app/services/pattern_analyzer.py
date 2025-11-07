"""
Pattern Analyzer Service

Detects error patterns and analyzes context evolution in logs.
Instead of sending the same error 100 times, groups similar errors and tracks how their context changes.

Example:
  "Connection timeout" - 100 occurrences, 3 patterns:
  - Pattern A (70x): Normal retry → Recovery
  - Pattern B (25x): Retry → Service degraded
  - Pattern C (5x): Immediate crash after error
"""
from typing import List, Dict, Optional, Tuple
from dataclasses import dataclass
from collections import defaultdict
import difflib
import re
import logging

logger = logging.getLogger(__name__)


@dataclass
class LogEntry:
    """Structured log entry."""
    timestamp: str
    level: str
    service: str
    message: str
    context_before: List[str]  # Lines before this entry
    context_after: List[str]   # Lines after this entry
    line_number: int


@dataclass
class ErrorPattern:
    """Represents a pattern of similar errors."""
    error_signature: str        # Simplified error message (variables replaced)
    occurrences: int
    first_seen: str             # Timestamp
    last_seen: str              # Timestamp
    context_variants: List['ContextVariant']
    example_lines: List[int]    # Line numbers of representative examples


@dataclass
class ContextVariant:
    """A distinct context pattern for an error."""
    count: int
    context_before_summary: str
    context_after_summary: str
    significance: str           # "normal", "degrading", "critical"


class PatternAnalyzer:
    """Analyzes logs to detect patterns and context evolution."""

    # Context window size (lines before/after error)
    CONTEXT_WINDOW = 5

    # Similarity threshold for grouping errors (0.0-1.0)
    SIMILARITY_THRESHOLD = 0.8

    @staticmethod
    def extract_error_signature(message: str) -> str:
        """
        Extract a normalized error signature by replacing variable parts.

        Examples:
          "Timeout after 5 seconds" → "Timeout after N seconds"
          "Failed to connect to 192.168.1.5" → "Failed to connect to IP"
          "Error ID: 12345" → "Error ID: N"
        """
        # Replace IP addresses FIRST (before numbers)
        sig = re.sub(r'\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b', 'IP', message)

        # Then replace remaining numbers with N
        sig = re.sub(r'\b\d+\b', 'N', sig)

        # Replace hex IDs
        sig = re.sub(r'\b[0-9a-fA-F]{8,}\b', 'HEX', sig)

        # Replace file paths
        sig = re.sub(r'/[\w/.-]+', '/PATH', sig)

        # Replace timestamps (ISO format)
        sig = re.sub(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}', 'TIMESTAMP', sig)

        return sig.strip()

    @staticmethod
    def parse_log_entries(log_content: str, service: str) -> List[LogEntry]:
        """
        Parse log content into structured entries with context.

        Args:
            log_content: Raw log text
            service: Service name

        Returns:
            List of LogEntry objects
        """
        lines = log_content.split('\n')
        entries = []

        for i, line in enumerate(lines):
            if not line.strip():
                continue

            # Try to extract timestamp and level
            timestamp = None
            level = None

            # ISO format: 2025-11-06T14:32:15
            iso_match = re.match(r'(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})', line)
            if iso_match:
                timestamp = iso_match.group(1)

            # Log level (ERROR, WARN, etc.)
            level_match = re.search(r'\b(ERROR|WARN|WARNING|CRITICAL|FATAL|FAIL|INFO|DEBUG)\b', line, re.IGNORECASE)
            if level_match:
                level = level_match.group(1).upper()

            # Extract message (everything after the level)
            if level_match:
                message = line[level_match.end():].strip()
            else:
                message = line.strip()

            # Get context before and after
            context_before = [
                lines[j] for j in range(max(0, i - PatternAnalyzer.CONTEXT_WINDOW), i)
                if j < len(lines) and lines[j].strip()
            ]

            context_after = [
                lines[j] for j in range(i + 1, min(len(lines), i + 1 + PatternAnalyzer.CONTEXT_WINDOW))
                if j < len(lines) and lines[j].strip()
            ]

            entry = LogEntry(
                timestamp=timestamp or "unknown",
                level=level or "INFO",
                service=service,
                message=message,
                context_before=context_before,
                context_after=context_after,
                line_number=i + 1
            )

            entries.append(entry)

        return entries

    @staticmethod
    def group_similar_errors(entries: List[LogEntry]) -> List[ErrorPattern]:
        """
        Group similar error entries into patterns.

        Args:
            entries: List of log entries

        Returns:
            List of error patterns
        """
        # Filter to only error/warning entries
        error_entries = [e for e in entries if e.level in ['ERROR', 'WARN', 'WARNING', 'CRITICAL', 'FATAL', 'FAIL']]

        if not error_entries:
            return []

        # Group by signature
        signature_groups = defaultdict(list)
        for entry in error_entries:
            sig = PatternAnalyzer.extract_error_signature(entry.message)
            signature_groups[sig].append(entry)

        # Build patterns
        patterns = []
        for signature, group_entries in signature_groups.items():
            # Analyze context variants
            context_variants = PatternAnalyzer.analyze_context_variants(group_entries)

            pattern = ErrorPattern(
                error_signature=signature,
                occurrences=len(group_entries),
                first_seen=group_entries[0].timestamp,
                last_seen=group_entries[-1].timestamp,
                context_variants=context_variants,
                example_lines=[e.line_number for e in group_entries[:3]]  # First 3 examples
            )

            patterns.append(pattern)

        # Sort by occurrence count (most common first)
        patterns.sort(key=lambda p: p.occurrences, reverse=True)

        return patterns

    @staticmethod
    def analyze_context_variants(entries: List[LogEntry]) -> List[ContextVariant]:
        """
        Analyze context variations for a group of similar errors.

        Detects patterns like:
        - Normal recovery
        - Degrading behavior
        - Critical failures

        Args:
            entries: List of similar log entries

        Returns:
            List of context variants
        """
        if not entries:
            return []

        # Group by context similarity
        context_groups = []

        for entry in entries:
            # Summarize context
            before_summary = ' '.join(entry.context_before[-3:])  # Last 3 lines before
            after_summary = ' '.join(entry.context_after[:3])      # First 3 lines after

            # Find matching group
            found_group = False
            for group in context_groups:
                # Compare with first entry in group
                first_entry = group[0]
                first_before = ' '.join(first_entry.context_before[-3:])
                first_after = ' '.join(first_entry.context_after[:3])

                # Calculate similarity
                before_sim = difflib.SequenceMatcher(None, before_summary, first_before).ratio()
                after_sim = difflib.SequenceMatcher(None, after_summary, first_after).ratio()

                if before_sim > 0.7 and after_sim > 0.7:
                    group.append(entry)
                    found_group = True
                    break

            if not found_group:
                context_groups.append([entry])

        # Build context variants
        variants = []
        for group in context_groups:
            first_entry = group[0]
            before_summary = ' | '.join([line.strip()[:50] for line in first_entry.context_before[-2:]])
            after_summary = ' | '.join([line.strip()[:50] for line in first_entry.context_after[:2]])

            # Determine significance
            significance = PatternAnalyzer.assess_significance(first_entry)

            variant = ContextVariant(
                count=len(group),
                context_before_summary=before_summary if before_summary else "(no context before)",
                context_after_summary=after_summary if after_summary else "(no context after)",
                significance=significance
            )

            variants.append(variant)

        # Sort by count (most common first)
        variants.sort(key=lambda v: v.count, reverse=True)

        return variants

    @staticmethod
    def assess_significance(entry: LogEntry) -> str:
        """
        Assess the significance of an error based on context.

        Returns:
            "normal", "degrading", or "critical"
        """
        context_text = ' '.join(entry.context_after).lower()

        # Critical indicators
        critical_keywords = ['crash', 'fatal', 'abort', 'killed', 'terminated', 'panic', 'core dump']
        if any(keyword in context_text for keyword in critical_keywords):
            return "critical"

        # Degrading indicators
        degrading_keywords = ['unhealthy', 'degraded', 'failing', 'timeout', 'retry failed', 'giving up']
        if any(keyword in context_text for keyword in degrading_keywords):
            return "degrading"

        # Normal recovery indicators
        recovery_keywords = ['retry', 'recovered', 'success', 'completed', 'resolved']
        if any(keyword in context_text for keyword in recovery_keywords):
            return "normal"

        return "normal"

    @staticmethod
    def generate_pattern_summary(patterns: List[ErrorPattern], max_patterns: int = 10) -> str:
        """
        Generate a human-readable summary of error patterns.

        Args:
            patterns: List of error patterns
            max_patterns: Maximum number of patterns to include

        Returns:
            Formatted summary string
        """
        if not patterns:
            return "No error patterns detected."

        summary_lines = []
        summary_lines.append(f"## Error Pattern Analysis")
        summary_lines.append(f"Found {len(patterns)} distinct error pattern(s)\n")

        for i, pattern in enumerate(patterns[:max_patterns], 1):
            summary_lines.append(f"### Pattern {i}: {pattern.error_signature}")
            summary_lines.append(f"**Occurrences:** {pattern.occurrences}")
            summary_lines.append(f"**First seen:** {pattern.first_seen}")
            summary_lines.append(f"**Last seen:** {pattern.last_seen}")

            if pattern.context_variants:
                summary_lines.append(f"**Context variants:** {len(pattern.context_variants)}")

                for j, variant in enumerate(pattern.context_variants[:3], 1):  # Top 3 variants
                    summary_lines.append(f"\n**Variant {j}** ({variant.count}x) - *{variant.significance}*")
                    summary_lines.append(f"  Before: {variant.context_before_summary}")
                    summary_lines.append(f"  After:  {variant.context_after_summary}")

            summary_lines.append("")  # Blank line

        if len(patterns) > max_patterns:
            summary_lines.append(f"... and {len(patterns) - max_patterns} more patterns")

        return '\n'.join(summary_lines)

    @staticmethod
    def analyze_logs(log_content: str, service: str) -> Tuple[List[ErrorPattern], str]:
        """
        Main entry point: Analyze logs and return patterns with summary.

        Args:
            log_content: Raw log text
            service: Service name

        Returns:
            (patterns, summary_text)
        """
        logger.info(f"🔍 Analyzing patterns for {service} ({len(log_content)} chars)")

        # Parse entries
        entries = PatternAnalyzer.parse_log_entries(log_content, service)
        logger.info(f"  Parsed {len(entries)} log entries")

        # Group into patterns
        patterns = PatternAnalyzer.group_similar_errors(entries)
        logger.info(f"  Found {len(patterns)} error patterns")

        # Generate summary
        summary = PatternAnalyzer.generate_pattern_summary(patterns)

        return patterns, summary
