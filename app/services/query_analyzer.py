"""
Query Analyzer Service

Extracts semantic concepts from user queries for intelligent log filtering.

Example:
  Query: "Why is Jellyfin buffering during transcoding?"
  Concepts: ["buffer", "transcode", "ffmpeg", "codec", "stream", "bandwidth", "network"]

This allows filtering logs to only relevant lines, reducing tokens by 50-70% on top of preprocessing.
"""
from typing import List, Set, Dict
from dataclasses import dataclass
import re
import logging

logger = logging.getLogger(__name__)


@dataclass
class QueryConcepts:
    """Extracted concepts from a query."""
    primary_terms: List[str]      # Direct words from query
    expanded_terms: List[str]      # Related technical terms
    error_indicators: List[str]    # Error-related words
    all_terms: Set[str]            # All terms combined


class QueryAnalyzer:
    """Analyzes user queries to extract relevant concepts for log filtering."""

    # Domain-specific concept expansions
    CONCEPT_MAP = {
        # Media/Video concepts
        'buffer': ['buffer', 'buffering', 'stall', 'pause', 'lag', 'delay', 'latency'],
        'transcode': ['transcode', 'transcoding', 'encode', 'encoding', 'decode', 'ffmpeg', 'codec', 'h264', 'hevc', 'av1'],
        'playback': ['playback', 'play', 'stream', 'streaming', 'video', 'audio', 'media'],
        'quality': ['quality', 'resolution', 'bitrate', '1080p', '4k', '720p', 'bandwidth'],

        # Download concepts
        'download': ['download', 'downloading', 'fetch', 'retrieve', 'get', 'pull'],
        'upload': ['upload', 'uploading', 'push', 'send', 'post'],
        'import': ['import', 'importing', 'copy', 'move', 'organize', 'rename'],
        'extract': ['extract', 'unpack', 'unrar', 'unzip', 'decompress', 'par2'],

        # Network concepts
        'connection': ['connection', 'connect', 'socket', 'tcp', 'http', 'https', 'ssl', 'tls'],
        'timeout': ['timeout', 'timed out', 'expired', 'deadline', 'wait'],
        'network': ['network', 'ethernet', 'wifi', 'dns', 'ping', 'latency', 'packet'],

        # Performance concepts
        'slow': ['slow', 'slowness', 'performance', 'lag', 'delay', 'latency'],
        'cpu': ['cpu', 'processor', 'load', 'usage', 'utilization', 'core', 'thread'],
        'memory': ['memory', 'ram', 'oom', 'leak', 'allocation', 'heap'],
        'disk': ['disk', 'storage', 'space', 'full', 'io', 'read', 'write', 'iops'],

        # Error concepts
        'fail': ['fail', 'failure', 'failed', 'error', 'exception', 'crash'],
        'error': ['error', 'err', 'exception', 'fault', 'critical', 'fatal'],
        'timeout': ['timeout', 'timed out', 'deadline exceeded'],

        # Hardware concepts
        'gpu': ['gpu', 'graphics', 'video card', 'nvidia', 'amd', 'intel', 'arc', 'quicksync', 'vaapi', 'dri'],
        'hardware': ['hardware', 'device', 'peripheral', 'driver'],

        # Service-specific
        'jellyfin': ['jellyfin', 'media', 'plex', 'emby', 'library', 'metadata'],
        'sabnzbd': ['sabnzbd', 'usenet', 'nzb', 'newsgroup', 'nntp'],
        'radarr': ['radarr', 'movie', 'film', 'cinema'],
        'sonarr': ['sonarr', 'tv', 'show', 'series', 'episode'],
    }

    # Words that indicate errors or problems
    ERROR_INDICATORS = [
        'error', 'fail', 'failure', 'failed', 'crash', 'crashed', 'exception',
        'timeout', 'timed out', 'refused', 'denied', 'forbidden', 'unauthorized',
        'not found', '404', '500', 'critical', 'fatal', 'panic', 'abort',
        'invalid', 'corrupt', 'corrupted', 'broken', 'missing', 'unavailable',
        'unreachable', 'down', 'offline', 'disconnected', 'issue', 'problem'
    ]

    # Stop words to ignore
    STOP_WORDS = {
        'a', 'an', 'the', 'is', 'are', 'was', 'were', 'be', 'been', 'being',
        'have', 'has', 'had', 'do', 'does', 'did', 'will', 'would', 'should',
        'could', 'can', 'may', 'might', 'must', 'shall', 'i', 'you', 'he', 'she',
        'it', 'we', 'they', 'me', 'him', 'her', 'us', 'them', 'my', 'your',
        'his', 'her', 'its', 'our', 'their', 'this', 'that', 'these', 'those',
        'what', 'which', 'who', 'when', 'where', 'why', 'how', 'in', 'on',
        'at', 'to', 'for', 'of', 'with', 'from', 'by', 'as', 'and', 'or',
        'but', 'not', 'so', 'if', 'than', 'because', 'while', 'after', 'before'
    }

    @staticmethod
    def extract_primary_terms(query: str) -> List[str]:
        """
        Extract primary terms from query.

        Args:
            query: User query string

        Returns:
            List of significant words from query
        """
        # Convert to lowercase
        query_lower = query.lower()

        # Remove punctuation except hyphens and underscores
        query_clean = re.sub(r'[^\w\s-]', ' ', query_lower)

        # Split into words
        words = query_clean.split()

        # Filter stop words and short words
        significant_words = [
            w for w in words
            if w not in QueryAnalyzer.STOP_WORDS and len(w) > 2
        ]

        return significant_words

    @staticmethod
    def expand_concepts(primary_terms: List[str]) -> List[str]:
        """
        Expand primary terms to related concepts.

        Args:
            primary_terms: List of words from query

        Returns:
            List of expanded related terms
        """
        expanded = set()

        for term in primary_terms:
            # Check if term is in concept map
            if term in QueryAnalyzer.CONCEPT_MAP:
                expanded.update(QueryAnalyzer.CONCEPT_MAP[term])

            # Check if term is a substring of any concept
            for concept_key, concept_terms in QueryAnalyzer.CONCEPT_MAP.items():
                if term in concept_key or concept_key in term:
                    expanded.update(concept_terms)

        return list(expanded)

    @staticmethod
    def identify_error_indicators(query: str) -> List[str]:
        """
        Identify error-related terms in query.

        Args:
            query: User query

        Returns:
            List of error indicator terms found
        """
        query_lower = query.lower()
        found_indicators = []

        for indicator in QueryAnalyzer.ERROR_INDICATORS:
            if indicator in query_lower:
                found_indicators.append(indicator)

        return found_indicators

    @staticmethod
    def analyze(query: str) -> QueryConcepts:
        """
        Main entry point: Analyze query and extract concepts.

        Args:
            query: User query string

        Returns:
            QueryConcepts with all extracted terms
        """
        logger.info(f"🔍 Analyzing query: {query[:50]}...")

        # Extract primary terms
        primary_terms = QueryAnalyzer.extract_primary_terms(query)

        # Expand to related concepts
        expanded_terms = QueryAnalyzer.expand_concepts(primary_terms)

        # Identify error indicators
        error_indicators = QueryAnalyzer.identify_error_indicators(query)

        # Combine all terms
        all_terms = set(primary_terms + expanded_terms + error_indicators)

        # Remove duplicates from lists
        primary_terms = list(set(primary_terms))
        expanded_terms = list(set(expanded_terms))
        error_indicators = list(set(error_indicators))

        concepts = QueryConcepts(
            primary_terms=primary_terms,
            expanded_terms=expanded_terms,
            error_indicators=error_indicators,
            all_terms=all_terms
        )

        logger.info(
            f"  Primary: {len(concepts.primary_terms)} terms, "
            f"Expanded: {len(concepts.expanded_terms)} terms, "
            f"Total: {len(concepts.all_terms)} unique terms"
        )

        return concepts

    @staticmethod
    def score_log_line(log_line: str, concepts: QueryConcepts) -> float:
        """
        Score a log line for relevance to query concepts.

        Args:
            log_line: Single log line
            concepts: Query concepts to match against

        Returns:
            Relevance score (0.0-1.0)
        """
        if not log_line or not concepts.all_terms:
            return 0.0

        line_lower = log_line.lower()
        matches = 0
        max_score = len(concepts.all_terms)

        # Count matches
        for term in concepts.all_terms:
            if term in line_lower:
                matches += 1

        # Calculate score
        if max_score == 0:
            return 0.0

        base_score = matches / max_score

        # Boost if error indicators present
        if concepts.error_indicators:
            for indicator in concepts.error_indicators:
                if indicator in line_lower:
                    base_score = min(1.0, base_score * 1.5)  # 50% boost
                    break

        # Boost if primary terms present
        primary_matches = sum(1 for term in concepts.primary_terms if term in line_lower)
        if primary_matches > 0:
            base_score = min(1.0, base_score * (1 + primary_matches * 0.2))

        return base_score

    @staticmethod
    def filter_logs_by_relevance(
        log_content: str,
        concepts: QueryConcepts,
        threshold: float = 0.1,
        context_lines: int = 3
    ) -> str:
        """
        Filter logs to only relevant lines based on query concepts.

        Args:
            log_content: Full log content
            concepts: Query concepts
            threshold: Minimum relevance score to include (0.0-1.0)
            context_lines: Number of lines to include before/after matches

        Returns:
            Filtered log content with only relevant sections
        """
        lines = log_content.split('\n')

        if not lines:
            return ""

        # Score each line
        scores = [QueryAnalyzer.score_log_line(line, concepts) for line in lines]

        # Find relevant line indices
        relevant_indices = set()

        for i, score in enumerate(scores):
            if score >= threshold:
                # Add this line and context
                for offset in range(-context_lines, context_lines + 1):
                    idx = i + offset
                    if 0 <= idx < len(lines):
                        relevant_indices.add(idx)

        # Build filtered content
        if not relevant_indices:
            # No matches, return empty or summary
            return ""

        # Sort indices
        sorted_indices = sorted(relevant_indices)

        # Build output with gap indicators
        filtered_lines = []
        last_idx = -10

        for idx in sorted_indices:
            # Add gap indicator if there's a jump
            if idx - last_idx > 1:
                if filtered_lines:  # Don't add at start
                    filtered_lines.append("... [gap in logs] ...")

            filtered_lines.append(lines[idx])
            last_idx = idx

        filtered_content = '\n'.join(filtered_lines)

        # Calculate reduction
        original_size = len(log_content)
        filtered_size = len(filtered_content)
        reduction = ((original_size - filtered_size) / original_size * 100) if original_size > 0 else 0

        logger.info(
            f"  Filtered: {len(filtered_lines)}/{len(lines)} lines kept "
            f"({reduction:.1f}% reduction)"
        )

        return filtered_content

    @staticmethod
    def should_apply_filtering(query: str, log_size_kb: float) -> bool:
        """
        Determine if query-based filtering should be applied.

        Args:
            query: User query
            log_size_kb: Size of logs in KB

        Returns:
            True if filtering should be applied
        """
        # Apply if:
        # 1. Logs are large (>50KB)
        # 2. Query is specific (has primary terms)

        if log_size_kb < 50:
            return False  # Logs are small, don't bother

        concepts = QueryAnalyzer.analyze(query)

        if len(concepts.primary_terms) < 2:
            return False  # Query too vague

        return True
