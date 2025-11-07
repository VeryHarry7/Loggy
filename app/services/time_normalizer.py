"""
Time Normalizer Service

Normalizes timestamps from various log formats to UTC for cross-service correlation.
Different services use different timestamp formats - this unifies them for timeline analysis.

Supported formats:
- ISO 8601: 2025-11-06T14:32:15 or 2025-11-06T14:32:15.123Z
- Syslog: Nov  6 14:32:15
- Docker: 2025-11-06T14:32:15.123456789Z
- Unix timestamp: 1730906035 or 1730906035.123
- Human readable: 2025-11-06 14:32:15
"""
from datetime import datetime, timezone
from typing import Optional, Tuple
from dataclasses import dataclass
import re
import logging

logger = logging.getLogger(__name__)


@dataclass
class NormalizedTimestamp:
    """Normalized timestamp result."""
    utc_datetime: datetime
    original_string: str
    format_detected: str
    confidence: float  # 0.0-1.0


class TimeNormalizer:
    """Service for normalizing timestamps across different log formats."""

    # Month name to number mapping for syslog format
    MONTH_MAP = {
        'Jan': 1, 'Feb': 2, 'Mar': 3, 'Apr': 4, 'May': 5, 'Jun': 6,
        'Jul': 7, 'Aug': 8, 'Sep': 9, 'Oct': 10, 'Nov': 11, 'Dec': 12
    }

    @staticmethod
    def parse_iso8601(timestamp_str: str) -> Optional[NormalizedTimestamp]:
        """
        Parse ISO 8601 format timestamps.

        Formats:
        - 2025-11-06T14:32:15
        - 2025-11-06T14:32:15Z
        - 2025-11-06T14:32:15.123Z
        - 2025-11-06T14:32:15+00:00
        - 2025-11-06T14:32:15-05:00

        Returns:
            NormalizedTimestamp or None if parse fails
        """
        try:
            # Try with timezone info
            if 'Z' in timestamp_str or '+' in timestamp_str or timestamp_str.count('-') > 2:
                dt = datetime.fromisoformat(timestamp_str.replace('Z', '+00:00'))
                return NormalizedTimestamp(
                    utc_datetime=dt.astimezone(timezone.utc),
                    original_string=timestamp_str,
                    format_detected="ISO 8601 (with timezone)",
                    confidence=1.0
                )
            else:
                # No timezone, assume UTC
                dt = datetime.fromisoformat(timestamp_str)
                dt = dt.replace(tzinfo=timezone.utc)
                return NormalizedTimestamp(
                    utc_datetime=dt,
                    original_string=timestamp_str,
                    format_detected="ISO 8601 (assumed UTC)",
                    confidence=0.9  # Slightly lower confidence
                )
        except (ValueError, AttributeError):
            return None

    @staticmethod
    def parse_docker(timestamp_str: str) -> Optional[NormalizedTimestamp]:
        """
        Parse Docker timestamp format (RFC3339Nano).

        Format: 2025-11-06T14:32:15.123456789Z

        Returns:
            NormalizedTimestamp or None if parse fails
        """
        try:
            # Docker uses nanosecond precision, Python only supports microseconds
            # Truncate to 6 decimal places (microseconds)
            if '.' in timestamp_str and 'Z' in timestamp_str:
                parts = timestamp_str.split('.')
                if len(parts) == 2:
                    base = parts[0]
                    fractional = parts[1].rstrip('Z')
                    # Take only first 6 digits (microseconds)
                    fractional = fractional[:6].ljust(6, '0')
                    normalized = f"{base}.{fractional}Z"

                    dt = datetime.fromisoformat(normalized.replace('Z', '+00:00'))
                    return NormalizedTimestamp(
                        utc_datetime=dt.astimezone(timezone.utc),
                        original_string=timestamp_str,
                        format_detected="Docker (RFC3339Nano)",
                        confidence=1.0
                    )
        except (ValueError, AttributeError, IndexError):
            pass

        # Fall back to ISO8601 parser
        return TimeNormalizer.parse_iso8601(timestamp_str)

    @staticmethod
    def parse_syslog(timestamp_str: str, current_year: Optional[int] = None) -> Optional[NormalizedTimestamp]:
        """
        Parse syslog timestamp format.

        Format: Nov  6 14:32:15 or Nov 6 14:32:15

        Note: Syslog doesn't include year, so we assume current year.

        Args:
            timestamp_str: Timestamp string to parse
            current_year: Year to use (defaults to current year)

        Returns:
            NormalizedTimestamp or None if parse fails
        """
        # Pattern: Month Day Hour:Minute:Second
        pattern = r'([A-Z][a-z]{2})\s+(\d{1,2})\s+(\d{2}):(\d{2}):(\d{2})'
        match = re.match(pattern, timestamp_str)

        if not match:
            return None

        try:
            month_name, day, hour, minute, second = match.groups()

            if month_name not in TimeNormalizer.MONTH_MAP:
                return None

            month = TimeNormalizer.MONTH_MAP[month_name]
            year = current_year or datetime.now(timezone.utc).year

            dt = datetime(
                year=year,
                month=month,
                day=int(day),
                hour=int(hour),
                minute=int(minute),
                second=int(second),
                tzinfo=timezone.utc
            )

            return NormalizedTimestamp(
                utc_datetime=dt,
                original_string=timestamp_str,
                format_detected="Syslog (BSD)",
                confidence=0.8  # Lower confidence due to missing year
            )
        except (ValueError, KeyError):
            return None

    @staticmethod
    def parse_unix_timestamp(timestamp_str: str) -> Optional[NormalizedTimestamp]:
        """
        Parse Unix timestamp (seconds since epoch).

        Formats:
        - 1730906035 (seconds)
        - 1730906035.123 (seconds with fractional)

        Returns:
            NormalizedTimestamp or None if parse fails
        """
        try:
            timestamp = float(timestamp_str)

            # Sanity check: should be between 2000 and 2100
            # (946684800 to 4102444800)
            if timestamp < 946684800 or timestamp > 4102444800:
                return None

            dt = datetime.fromtimestamp(timestamp, tz=timezone.utc)

            return NormalizedTimestamp(
                utc_datetime=dt,
                original_string=timestamp_str,
                format_detected="Unix timestamp",
                confidence=1.0
            )
        except (ValueError, OSError):
            return None

    @staticmethod
    def parse_human_readable(timestamp_str: str) -> Optional[NormalizedTimestamp]:
        """
        Parse human-readable timestamp formats.

        Formats:
        - 2025-11-06 14:32:15
        - 2025/11/06 14:32:15
        - 11/06/2025 14:32:15

        Returns:
            NormalizedTimestamp or None if parse fails
        """
        # Try YYYY-MM-DD HH:MM:SS
        pattern1 = r'(\d{4})[-/](\d{2})[-/](\d{2})\s+(\d{2}):(\d{2}):(\d{2})'
        match = re.match(pattern1, timestamp_str)

        if match:
            try:
                year, month, day, hour, minute, second = map(int, match.groups())
                dt = datetime(year, month, day, hour, minute, second, tzinfo=timezone.utc)
                return NormalizedTimestamp(
                    utc_datetime=dt,
                    original_string=timestamp_str,
                    format_detected="Human readable (YYYY-MM-DD HH:MM:SS)",
                    confidence=0.9
                )
            except ValueError:
                pass

        # Try MM/DD/YYYY HH:MM:SS
        pattern2 = r'(\d{2})[-/](\d{2})[-/](\d{4})\s+(\d{2}):(\d{2}):(\d{2})'
        match = re.match(pattern2, timestamp_str)

        if match:
            try:
                month, day, year, hour, minute, second = map(int, match.groups())
                dt = datetime(year, month, day, hour, minute, second, tzinfo=timezone.utc)
                return NormalizedTimestamp(
                    utc_datetime=dt,
                    original_string=timestamp_str,
                    format_detected="Human readable (MM/DD/YYYY HH:MM:SS)",
                    confidence=0.9
                )
            except ValueError:
                pass

        return None

    @staticmethod
    def normalize(timestamp_str: str, current_year: Optional[int] = None) -> Optional[NormalizedTimestamp]:
        """
        Main entry point: Attempt to normalize any timestamp format.

        Tries formats in order of likelihood:
        1. ISO 8601 (most common in modern logs)
        2. Docker (RFC3339Nano)
        3. Unix timestamp
        4. Human readable
        5. Syslog (last because it's ambiguous)

        Args:
            timestamp_str: Timestamp string to normalize
            current_year: Year to use for syslog format (defaults to current year)

        Returns:
            NormalizedTimestamp or None if no format matches
        """
        if not timestamp_str or not isinstance(timestamp_str, str):
            return None

        timestamp_str = timestamp_str.strip()

        # Try ISO 8601 first (most common)
        if 'T' in timestamp_str or timestamp_str.count('-') >= 2:
            result = TimeNormalizer.parse_iso8601(timestamp_str)
            if result:
                return result

        # Try Docker format
        if '.' in timestamp_str and ('Z' in timestamp_str or '+' in timestamp_str):
            result = TimeNormalizer.parse_docker(timestamp_str)
            if result:
                return result

        # Try Unix timestamp
        if timestamp_str.replace('.', '').isdigit():
            result = TimeNormalizer.parse_unix_timestamp(timestamp_str)
            if result:
                return result

        # Try human readable
        if ' ' in timestamp_str and (':' in timestamp_str):
            result = TimeNormalizer.parse_human_readable(timestamp_str)
            if result:
                return result

        # Try syslog last (most ambiguous)
        result = TimeNormalizer.parse_syslog(timestamp_str, current_year)
        if result:
            return result

        # No format matched
        logger.warning(f"Failed to parse timestamp: {timestamp_str}")
        return None

    @staticmethod
    def extract_and_normalize(log_line: str, current_year: Optional[int] = None) -> Tuple[Optional[NormalizedTimestamp], str]:
        """
        Extract timestamp from a log line and normalize it.

        Args:
            log_line: Full log line
            current_year: Year for syslog parsing

        Returns:
            (NormalizedTimestamp or None, remaining_log_content)
        """
        # Try to extract timestamp from common positions

        # Pattern 1: ISO timestamp at start
        iso_match = re.match(r'^(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?)', log_line)
        if iso_match:
            timestamp_str = iso_match.group(1)
            remaining = log_line[len(timestamp_str):].strip()
            normalized = TimeNormalizer.normalize(timestamp_str, current_year)
            return normalized, remaining

        # Pattern 2: Syslog format at start
        syslog_match = re.match(r'^([A-Z][a-z]{2}\s+\d{1,2}\s+\d{2}:\d{2}:\d{2})', log_line)
        if syslog_match:
            timestamp_str = syslog_match.group(1)
            remaining = log_line[len(timestamp_str):].strip()
            normalized = TimeNormalizer.normalize(timestamp_str, current_year)
            return normalized, remaining

        # Pattern 3: Bracketed timestamp [2025-11-06 14:32:15]
        bracket_match = re.match(r'^\[([^\]]+)\]', log_line)
        if bracket_match:
            timestamp_str = bracket_match.group(1)
            remaining = log_line[len(bracket_match.group(0)):].strip()
            normalized = TimeNormalizer.normalize(timestamp_str, current_year)
            if normalized:
                return normalized, remaining

        # No timestamp found
        return None, log_line

    @staticmethod
    def build_timeline(entries: list, time_window_seconds: int = 60) -> list:
        """
        Build a correlated timeline from multiple log entries.

        Groups entries that occurred within time_window_seconds of each other.

        Args:
            entries: List of tuples (NormalizedTimestamp, service, message)
            time_window_seconds: Window size for grouping (default 60s)

        Returns:
            List of timeline groups: [{
                'start_time': datetime,
                'end_time': datetime,
                'entries': [...]
            }]
        """
        if not entries:
            return []

        # Sort by timestamp
        sorted_entries = sorted(entries, key=lambda e: e[0].utc_datetime)

        timeline = []
        current_group = {
            'start_time': sorted_entries[0][0].utc_datetime,
            'end_time': sorted_entries[0][0].utc_datetime,
            'entries': [sorted_entries[0]]
        }

        for entry in sorted_entries[1:]:
            timestamp = entry[0].utc_datetime
            time_diff = (timestamp - current_group['end_time']).total_seconds()

            if time_diff <= time_window_seconds:
                # Add to current group
                current_group['end_time'] = timestamp
                current_group['entries'].append(entry)
            else:
                # Start new group
                timeline.append(current_group)
                current_group = {
                    'start_time': timestamp,
                    'end_time': timestamp,
                    'entries': [entry]
                }

        # Add last group
        timeline.append(current_group)

        return timeline
