"""
Log file management and parsing service.
Handles reading, filtering, and extracting relevant log data.
Now includes intelligent preprocessing to reduce token usage by ~85%.
"""
import os
import re
import logging
from typing import List, Dict, Optional, Tuple
from datetime import datetime, timedelta
from collections import defaultdict

from app.config import settings

logger = logging.getLogger(__name__)
from app.services.pattern_analyzer import PatternAnalyzer
from app.services.query_analyzer import QueryAnalyzer
from app.services.time_normalizer import TimeNormalizer


class LogService:
    """Service for managing and reading log files."""
    
    # Keyword mapping for smart log selection (from PRD)
    KEYWORD_MAP = {
        'jellyfin': ['jellyfin', 'transcode', 'playback', 'ffmpeg', 'codec', 'media', 'trickplay', 'thumbnail', 'library', 'scan', 'metadata'],
        'sabnzbd': ['sabnzbd', 'download', 'usenet', 'nzb', 'par2', 'repair', 'extract', 'unpack'],
        'radarr': ['radarr', 'movie', 'import', 'quality', 'rename', 'upgrade'],
        'sonarr': ['sonarr', 'episode', 'series', 'tv', 'show', 'rename', 'upgrade'],
        'prowlarr': ['prowlarr', 'indexer', 'search', 'query'],
        'jellyseerr': ['jellyseerr', 'request', 'approval', 'notification'],
        'syslog': ['disk', 'array', 'parity', 'smart', 'temperature', 'syslog', 'mount', 'filesystem'],
        'network': ['network', 'connection', 'ethernet', 'wifi', 'dns', 'ping', 'latency'],
        'gpu': ['gpu', 'arc', 'intel', 'transcode', 'quicksync', 'dri', 'i915', 'vaapi', 'hwaccel'],
        'docker': ['docker', 'container', 'compose', 'image', 'volume'],
        'llama': ['llama', 'ollama', 'llm', 'inference', 'model']
    }
    
    # Keywords that indicate no logs are needed (stats/general questions)
    NO_LOGS_KEYWORDS = [
        'database size', 'stats', 'cost', 'token', 'conversation',
        'how many', 'total cost', 'total tokens', 'how much',
        'hello', 'hi ', 'hey ', 'thanks', 'thank you'
    ]
    
    @staticmethod
    def identify_relevant_services(user_message: str) -> List[str]:
        """
        Identify which services are relevant based on keywords in user message.
        Returns list of service names.
        
        Smart fallback:
        - Stats/general questions → return empty list (no logs needed)
        - No keyword match → return ['system'] (just system logs, not all services)
        """
        message_lower = user_message.lower()
        relevant_services = set()
    # Check if this is PURELY a greeting or stats question
        
        # Check if this is PURELY a greeting or stats question
        # Don't skip logs if there's actual troubleshooting content
        has_error_keywords = any(word in message_lower for word in ['error', 'fail', 'issue', 'problem', 'broken', 'smart', 'disk'])
        
        if not has_error_keywords:  # Only check NO_LOGS if no error keywords present
            if any(keyword in message_lower for keyword in LogService.NO_LOGS_KEYWORDS):
                return []  # No logs needed!
        
        # Check for service-specific keywords
        for service, keywords in LogService.KEYWORD_MAP.items():
            if any(keyword in message_lower for keyword in keywords):
                relevant_services.add(service)

        # Smart fallback: If no keywords matched, just send system logs
        # (instead of ALL services which was causing $0.21 requests)
        if not relevant_services:
            relevant_services = {'syslog'}
        
        return list(relevant_services)

    @staticmethod
    def extract_time_range(user_message: str) -> int:
        """
        Extract the time range (days back) from the user's message.
        Returns number of days to look back (default 1 = last 24 hours).

        Recognizes patterns like:
        - "last week" / "past week" → 7 days
        - "last 3 days" / "past 3 days" → 3 days
        - "last 24 hours" / "past 24 hours" → 1 day
        - "last month" / "past month" → 30 days
        - "today" → 1 day
        - "yesterday" → 2 days
        - No match → 1 day (default)

        Args:
            user_message: The user's query text

        Returns:
            Number of days to look back (minimum 1, maximum 30)
        """
        message_lower = user_message.lower()

        # Pattern 1: "last/past X days/hours"
        # Examples: "last 3 days", "past 7 days", "last 48 hours"
        import re

        # Match "last/past N days"
        days_match = re.search(r'\b(?:last|past)\s+(\d+)\s+days?\b', message_lower)
        if days_match:
            days = int(days_match.group(1))
            return min(max(days, 1), 30)  # Clamp to 1-30 days

        # Match "last/past N hours"
        hours_match = re.search(r'\b(?:last|past)\s+(\d+)\s+hours?\b', message_lower)
        if hours_match:
            hours = int(hours_match.group(1))
            days = max(1, (hours + 23) // 24)  # Round up to nearest day, minimum 1
            return min(days, 30)

        # Pattern 2: Named time periods
        if re.search(r'\b(?:last|past)\s+week\b', message_lower):
            return 7

        if re.search(r'\b(?:last|past)\s+month\b', message_lower):
            return 30

        if re.search(r'\byesterday\b', message_lower):
            return 2  # Today + yesterday

        if re.search(r'\btoday\b', message_lower):
            return 1

        # Default: last 24 hours (1 day)
        return 1

    @staticmethod
    def get_log_file_path(service: str, date: Optional[str] = None) -> Optional[str]:
        """
        Get path to log file for a service and date.
        Date format: YYYYMMDD (defaults to today)

        Security: Sanitizes service name to prevent path traversal attacks.
        """
        # Sanitize service name: only allow alphanumeric, dash, and underscore
        safe_service = re.sub(r'[^a-zA-Z0-9_-]', '', service)

        # Return None if service name becomes empty after sanitization
        if not safe_service:
            return None

        if date is None:
            date = datetime.utcnow().strftime('%Y%m%d')

        log_file = f"{safe_service}-{date}.log"
        log_path = os.path.join(settings.logs_aggregated_path, log_file)

        # Defense-in-depth: Verify final path is within allowed directory
        # This prevents path traversal even if regex sanitization is bypassed
        try:
            real_log_path = os.path.abspath(log_path)
            real_allowed_dir = os.path.abspath(settings.logs_aggregated_path)

            if not real_log_path.startswith(real_allowed_dir + os.sep):
                logger.warning(f"Path traversal attempt detected: {log_path} escapes {real_allowed_dir}")
                return None
        except (ValueError, OSError) as e:
            logger.error(f"Error validating log path: {e}")
            return None

        if os.path.exists(log_path):
            return log_path

        return None
    
    @staticmethod
    def read_log_file(file_path: str, max_lines: Optional[int] = None) -> str:
        """Read log file content."""
        try:
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                if max_lines:
                    lines = []
                    for i, line in enumerate(f):
                        if i >= max_lines:
                            break
                        lines.append(line)
                    return ''.join(lines)
                else:
                    return f.read()
        except Exception as e:
            return f"Error reading log file: {str(e)}"
    
    @staticmethod
    def filter_errors_warnings(log_content: str) -> str:
        """Extract only ERROR, WARN, CRITICAL lines from logs."""
        lines = log_content.split('\n')
        filtered = [
            line for line in lines
            if any(level in line.upper() for level in ['ERROR', 'WARN', 'CRITICAL', 'FAIL', 'EXCEPTION'])
        ]
        return '\n'.join(filtered)
    
    @staticmethod
    def parse_log_line(line: str) -> Optional[Dict]:
        """
        Parse a log line into structured data.
        Returns: {time, level, service, message} or None if unparseable

        Supports multiple log formats:
        - [2025-01-01T12:00:00Z] [ERROR] message
        - 2025-01-01 12:00:00 ERROR: message
        - Jan  1 12:00:00 ERROR message
        - Docker format: timestamp [ERROR] message
        """
        # Format 1: [ISO timestamp] [LEVEL] message (most common)
        match = re.match(r'\[([\d\-T:Z\.]+)\].*?\[(ERR|ERROR|WARN|WARNING|CRITICAL|FAIL|EXCEPTION)\]\s*(.*)', line, re.IGNORECASE)
        if match:
            timestamp_str, level, message = match.groups()
            try:
                timestamp_str = timestamp_str.replace('Z', '+00:00')
                time = datetime.fromisoformat(timestamp_str)
                return {'time': time, 'level': level.upper(), 'message': message.strip(), 'raw': line}
            except:
                pass

        # Format 2: YYYY-MM-DD HH:MM:SS LEVEL: message
        match = re.match(r'(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2})\s+(ERR|ERROR|WARN|WARNING|CRITICAL|FAIL|EXCEPTION)[:\s]+(.*)', line, re.IGNORECASE)
        if match:
            timestamp_str, level, message = match.groups()
            try:
                time = datetime.strptime(timestamp_str, '%Y-%m-%d %H:%M:%S')
                return {'time': time, 'level': level.upper(), 'message': message.strip(), 'raw': line}
            except:
                pass

        # Format 3: Any line containing error keywords (fallback)
        # Use current time as placeholder, extract message
        error_keywords = ['ERROR', 'WARN', 'WARNING', 'CRITICAL', 'FAIL', 'EXCEPTION']
        line_upper = line.upper()
        for keyword in error_keywords:
            if keyword in line_upper:
                # Use a recent time as placeholder (won't affect deduplication logic)
                return {'time': datetime.utcnow(), 'level': keyword, 'message': line.strip(), 'raw': line}

        return None
    
    @staticmethod
    def preprocess_logs(logs: Dict[str, str], user_query: Optional[str] = None, use_pattern_analysis: bool = True) -> str:
        """
        Intelligent log preprocessing with advanced pattern detection and query filtering.
        Reduces 25KB of logs to ~2-3KB summary while preserving context.

        Process:
        1. Apply query-based filtering (if query provided)
        2. Parse all log lines into structured data
        3. Deduplicate identical errors (group by message)
        4. Use PatternAnalyzer for sophisticated error grouping
        5. Detect cross-service patterns (same error across multiple services)
        6. Build intelligent summary with:
           - Cross-service patterns (most important!)
           - Pattern analysis with context evolution
           - Top errors by frequency
           - Recent unique errors (last 30)
           - Temporal context preserved

        Args:
            logs: Dict of {filename: content}
            user_query: Optional user query for relevance filtering
            use_pattern_analysis: Whether to use advanced PatternAnalyzer

        Returns: Concise text summary (~2-3KB)
        """
        if not logs:
            return "No logs available for analysis."

        # Step 0: Apply query-based filtering if query provided
        query_concepts = None
        if user_query:
            query_concepts = QueryAnalyzer.analyze(user_query)

            # Calculate total log size
            total_size_kb = sum(len(content) for content in logs.values()) / 1024

            # Apply filtering if warranted
            if QueryAnalyzer.should_apply_filtering(user_query, total_size_kb):
                filtered_logs = {}
                for filename, content in logs.items():
                    filtered_content = QueryAnalyzer.filter_logs_by_relevance(
                        content,
                        query_concepts,
                        threshold=0.1,
                        context_lines=3
                    )
                    if filtered_content:
                        filtered_logs[filename] = filtered_content

                if filtered_logs:
                    logs = filtered_logs
                    logger.info("✓ Query-based filtering applied")

        # Step 1: Parse all errors from all services
        all_errors = []
        service_stats = defaultdict(lambda: {'total_errors': 0, 'error_types': set()})
        
        for filename, content in logs.items():
            service = filename.split('-')[0]  # jellyfin-20251031.log → jellyfin
            
            for line in content.split('\n'):
                if not line.strip():
                    continue
                
                parsed = LogService.parse_log_line(line)
                if parsed:
                    parsed['service'] = service
                    all_errors.append(parsed)
                    service_stats[service]['total_errors'] += 1
        
        if not all_errors:
            return "No errors found in logs."
        
        # Step 2: Group identical errors (deduplicate)
        # Use first 100 chars of message as key to group similar errors
        error_groups = defaultdict(lambda: {
            'message': '',
            'count': 0,
            'first_seen': None,
            'last_seen': None,
            'services': set(),
            'level': '',
            'examples': []
        })
        
        for error in all_errors:
            # Create key from first 100 chars (groups similar messages)
            key = error['message'][:100]
            
            group = error_groups[key]
            group['message'] = error['message']  # Keep full message
            group['count'] += 1
            group['level'] = error['level']
            group['services'].add(error['service'])
            
            # Track time range
            if group['first_seen'] is None:
                group['first_seen'] = error['time']
                group['last_seen'] = error['time']
            else:
                group['first_seen'] = min(group['first_seen'], error['time'])
                group['last_seen'] = max(group['last_seen'], error['time'])
            
            # Keep up to 2 example lines
            if len(group['examples']) < 2:
                group['examples'].append(error['raw'])
        
        # Step 3: Use PatternAnalyzer for advanced pattern detection (if enabled)
        pattern_analysis_summary = ""
        if use_pattern_analysis:
            for filename, content in logs.items():
                service = filename.split('-')[0]
                patterns_found, pattern_summary = PatternAnalyzer.analyze_logs(content, service)

                if patterns_found:
                    pattern_analysis_summary += f"\n## Pattern Analysis: {service}\n"
                    pattern_analysis_summary += pattern_summary + "\n"

        # Step 4: Detect cross-service patterns
        patterns = []
        for key, group in error_groups.items():
            if len(group['services']) > 1:  # Multiple services affected
                patterns.append(group)

        # Sort patterns by count (most frequent first)
        patterns.sort(key=lambda x: x['count'], reverse=True)
        
        # Step 5: Build the summary
        summary = "=== Intelligent Log Analysis ===\n\n"

        # Show query filtering info if applied
        if query_concepts:
            summary += "🔍 Query-Based Filtering Applied\n"
            summary += f"   Concepts: {', '.join(list(query_concepts.primary_terms)[:5])}\n"
            summary += f"   Filtering reduced logs by focusing on relevant sections\n\n"
        
        # Show service overview
        summary += "📊 Services Analyzed:\n"
        for service, stats in service_stats.items():
            summary += f"  • {service}: {stats['total_errors']} errors\n"
        summary += f"\nTotal errors found: {len(all_errors)}\n"
        summary += f"Unique error types: {len(error_groups)}\n\n"
        
        # Show cross-service patterns (MOST IMPORTANT!)
        if patterns:
            summary += "🔴 CROSS-SERVICE PATTERNS (likely related issues):\n\n"
            for i, pattern in enumerate(patterns[:5], 1):  # Top 5 patterns
                summary += f"{i}. {pattern['message'][:120]}\n"
                summary += f"   Occurrences: {pattern['count']}x across {len(pattern['services'])} services\n"
                summary += f"   Services: {', '.join(sorted(pattern['services']))}\n"
                summary += f"   Time range: {pattern['first_seen'].strftime('%H:%M:%S')} → {pattern['last_seen'].strftime('%H:%M:%S')}\n"
                
                # Show one example line
                if pattern['examples']:
                    summary += f"   Example: {pattern['examples'][0][:100]}...\n"
                summary += "\n"
        
        # Show top errors by frequency (single-service errors)
        single_service_errors = [g for g in error_groups.values() if len(g['services']) == 1]
        single_service_errors.sort(key=lambda x: x['count'], reverse=True)
        
        if single_service_errors:
            summary += "📈 TOP ERRORS BY FREQUENCY:\n\n"
            for i, group in enumerate(single_service_errors[:10], 1):  # Top 10
                service = list(group['services'])[0]
                summary += f"{i}. [{service}] {group['message'][:100]}\n"
                summary += f"   Count: {group['count']}x | Level: {group['level']} | "
                summary += f"Time range: {group['first_seen'].strftime('%H:%M:%S')} → {group['last_seen'].strftime('%H:%M:%S')}\n\n"
        
        # Show recent unique errors (last 30 distinct)
        summary += "🕐 RECENT UNIQUE ERRORS (last 30 distinct):\n\n"
        all_errors_sorted = sorted(all_errors, key=lambda x: x['time'], reverse=True)
        seen_messages = set()
        recent_count = 0
        
        for error in all_errors_sorted:
            # Use first 80 chars as uniqueness key
            msg_key = error['message'][:80]
            if msg_key not in seen_messages and recent_count < 30:
                summary += f"{error['time'].strftime('%H:%M:%S')} [{error['service']}] {error['level']}: "
                summary += f"{error['message'][:120]}\n"
                seen_messages.add(msg_key)
                recent_count += 1
        
        # Add advanced pattern analysis if available
        if pattern_analysis_summary:
            summary += "\n" + pattern_analysis_summary

        summary += f"\n--- End of Analysis ---\n"
        summary += f"(Processed {len(all_errors)} errors into {len(summary)} chars)\n"

        return summary
    
    @staticmethod
    def expand_context(
        file_path: str,
        line_number: int,
        context_size: int = 20,
        direction: str = "both"
    ) -> Optional[str]:
        """
        Fetch additional context around a specific log line.

        Args:
            file_path: Path to log file
            line_number: Line number to expand context around (1-indexed)
            context_size: Number of lines to include
            direction: "before", "after", or "both"

        Returns:
            Formatted log excerpt with line numbers or None if file not found
        """
        if not os.path.exists(file_path):
            return None

        try:
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                lines = f.readlines()

            total_lines = len(lines)

            if line_number < 1 or line_number > total_lines:
                return None

            # Calculate range
            if direction == "before":
                start = max(1, line_number - context_size)
                end = line_number
            elif direction == "after":
                start = line_number
                end = min(total_lines, line_number + context_size)
            else:  # both
                start = max(1, line_number - context_size)
                end = min(total_lines, line_number + context_size)

            # Build formatted output
            output = f"=== Context from {os.path.basename(file_path)} ===\n"
            output += f"Lines {start}-{end} (centered on line {line_number})\n\n"

            for i in range(start - 1, end):
                line_num = i + 1
                marker = ">>> " if line_num == line_number else "    "
                output += f"{marker}{line_num:5d} | {lines[i].rstrip()}\n"

            return output

        except (IOError, OSError) as e:
            logger.error(f"Error expanding context: {e}")
            return None

    @staticmethod
    def display_log_excerpt(
        file_path: str,
        start_line: int,
        end_line: int
    ) -> Optional[str]:
        """
        Display a specific range of log lines.

        Args:
            file_path: Path to log file
            start_line: Start line number (1-indexed)
            end_line: End line number (1-indexed)

        Returns:
            Formatted log excerpt or None if file not found
        """
        if not os.path.exists(file_path):
            return None

        try:
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                lines = f.readlines()

            total_lines = len(lines)

            if start_line < 1 or end_line > total_lines or start_line > end_line:
                return None

            # Build formatted output
            output = f"=== Excerpt from {os.path.basename(file_path)} ===\n"
            output += f"Lines {start_line}-{end_line}\n\n"

            for i in range(start_line - 1, end_line):
                line_num = i + 1
                output += f"    {line_num:5d} | {lines[i].rstrip()}\n"

            return output

        except (IOError, OSError) as e:
            logger.error(f"Error displaying excerpt: {e}")
            return None

    @staticmethod
    def search_log_for_pattern(
        file_path: str,
        search_pattern: str,
        context_lines: int = 3,
        max_matches: int = 10
    ) -> Optional[str]:
        """
        Search log file for a pattern and return matching sections with context.

        Args:
            file_path: Path to log file
            search_pattern: String or regex pattern to search for
            context_lines: Lines of context before/after match
            max_matches: Maximum number of matches to return

        Returns:
            Formatted search results or None if file not found
        """
        if not os.path.exists(file_path):
            return None

        try:
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                lines = f.readlines()

            matches = []
            for i, line in enumerate(lines):
                if re.search(search_pattern, line, re.IGNORECASE):
                    matches.append(i)

            if not matches:
                return f"No matches found for '{search_pattern}' in {os.path.basename(file_path)}"

            # Build output
            output = f"=== Search Results for '{search_pattern}' ===\n"
            output += f"Found {len(matches)} match(es) in {os.path.basename(file_path)}\n"
            output += f"Showing first {min(len(matches), max_matches)} match(es)\n\n"

            for match_num, line_idx in enumerate(matches[:max_matches], 1):
                line_num = line_idx + 1
                start = max(0, line_idx - context_lines)
                end = min(len(lines), line_idx + context_lines + 1)

                output += f"--- Match {match_num} (line {line_num}) ---\n"
                for i in range(start, end):
                    i_num = i + 1
                    marker = ">>> " if i == line_idx else "    "
                    output += f"{marker}{i_num:5d} | {lines[i].rstrip()}\n"
                output += "\n"

            return output

        except (IOError, OSError) as e:
            logger.error(f"Error searching log: {e}")
            return None

    @staticmethod
    def get_available_log_dates(service: str) -> List[str]:
        """
        Get all dates that have logs for this service.

        Args:
            service: Service name (e.g., 'jellyfin', 'sabnzbd')

        Returns:
            List of dates in YYYYMMDD format, sorted newest first
            Example: ['20251105', '20251104', '20251103']
        """
        # Sanitize service name
        safe_service = re.sub(r'[^a-zA-Z0-9_-]', '', service)
        if not safe_service:
            return []

        # Get logs directory
        logs_dir = settings.logs_aggregated_path
        if not os.path.exists(logs_dir):
            return []

        # Find all log files for this service
        pattern = f"{safe_service}-*.log"
        dates = []

        try:
            for filename in os.listdir(logs_dir):
                if filename.startswith(f"{safe_service}-") and filename.endswith('.log'):
                    # Extract date from filename: service-YYYYMMDD.log
                    parts = filename.replace('.log', '').split('-')
                    if len(parts) >= 2:
                        date_str = parts[-1]  # Get last part (date)
                        # Validate it's a date (8 digits)
                        if len(date_str) == 8 and date_str.isdigit():
                            dates.append(date_str)
        except Exception as e:
            return []

        # Sort newest first
        return sorted(dates, reverse=True)

    @staticmethod
    def get_log_metadata(service: str = None) -> Dict[str, Dict]:
        """
        Get metadata about available logs.

        Args:
            service: Optional service name. If None, returns metadata for all services.

        Returns:
            Dict of {service_name: {
                'files': int,
                'date_range': (earliest, latest),
                'total_size_kb': float,
                'dates': List[str]
            }}
        """
        logs_dir = settings.logs_aggregated_path
        if not os.path.exists(logs_dir):
            return {}

        metadata = {}

        # Determine which services to check
        if service:
            services_to_check = [service]
        else:
            # Get all unique service names from log files
            services_to_check = set()
            for filename in os.listdir(logs_dir):
                if filename.endswith('.log'):
                    # Extract service name: service-YYYYMMDD.log
                    parts = filename.replace('.log', '').split('-')
                    if len(parts) >= 2:
                        service_name = '-'.join(parts[:-1])  # Everything except last part (date)
                        services_to_check.add(service_name)

        # Gather metadata for each service
        for svc in services_to_check:
            dates = LogService.get_available_log_dates(svc)
            if not dates:
                continue

            total_size = 0
            for date in dates:
                log_path = LogService.get_log_file_path(svc, date)
                if log_path and os.path.exists(log_path):
                    total_size += os.path.getsize(log_path)

            metadata[svc] = {
                'files': len(dates),
                'date_range': (dates[-1], dates[0]) if dates else (None, None),  # (earliest, latest)
                'total_size_kb': total_size / 1024,
                'dates': dates
            }

        return metadata

    @staticmethod
    def estimate_log_cost(user_message: str) -> Dict:
        """
        Estimate the cost of loading logs for a message WITHOUT actually loading them.
        Returns: {
            'services': [...],
            'estimated_tokens': int,
            'estimated_cost': float,
            'source_files': [...]
        }
        """
        relevant_services = LogService.identify_relevant_services(user_message)

        if not relevant_services:
            return {
                'services': [],
                'estimated_tokens': 0,
                'estimated_cost': 0.0,
                'source_files': [],
                'needs_logs': False
            }

        # Check which log files exist and their sizes
        today = datetime.utcnow().strftime('%Y%m%d')
        yesterday = (datetime.utcnow() - timedelta(days=1)).strftime('%Y%m%d')

        total_size_kb = 0
        source_files = []

        for service in relevant_services:
            log_path = LogService.get_log_file_path(service, today)
            if not log_path:
                log_path = LogService.get_log_file_path(service, yesterday)

            if log_path and os.path.exists(log_path):
                file_size_kb = os.path.getsize(log_path) / 1024
                # After preprocessing, logs are typically 10-15% of original size
                estimated_processed_kb = file_size_kb * 0.12
                total_size_kb += estimated_processed_kb
                source_files.append(os.path.basename(log_path))

        # Rough estimate: 1KB ≈ 300 tokens (conservative)
        estimated_tokens = int(total_size_kb * 300)

        # Add base context tokens (system prompt, conversation history, etc.)
        estimated_tokens += 2000  # Base overhead

        # Calculate cost (input tokens only, since logs are input)
        # $3 per million input tokens
        estimated_cost = (estimated_tokens / 1_000_000) * 3.00

        return {
            'services': relevant_services,
            'estimated_tokens': estimated_tokens,
            'estimated_cost': estimated_cost,
            'source_files': source_files,
            'needs_logs': len(source_files) > 0
        }

    @staticmethod
    def load_logs_for_message(
        user_message: str,
        max_size_kb: int = 500,
        days_back: int = 1,
        services_override: Optional[List[str]] = None
    ) -> Tuple[Dict[str, str], List[str]]:
        """
        Load relevant logs based on user message.
        Returns dict of {filename: preprocessed_log_content}.

        NEW: Supports multi-day log loading instead of just today/yesterday.
        Returns preprocessed/summarized logs to reduce token usage by ~85%.

        Args:
            user_message: User's query
            max_size_kb: Maximum total log size to load (default 500KB)
            days_back: Number of days to look back (default 1 = last 24 hours)
            services_override: Optional list of services to load (overrides keyword matching)

        Returns:
            (preprocessed_logs_dict, source_filenames_list)
        """
        # Use override services if provided (from inference), otherwise use keyword matching
        if services_override:
            relevant_services = services_override
        else:
            relevant_services = LogService.identify_relevant_services(user_message)

        # If no services identified (stats question), return empty
        if not relevant_services:
            return {}, []

        raw_logs = {}
        source_filenames = []
        total_size_kb = 0

        # Load logs from multiple days for each service
        for service in relevant_services:
            # Get all available dates for this service
            available_dates = LogService.get_available_log_dates(service)

            if not available_dates:
                continue

            # Take the most recent N days
            dates_to_load = available_dates[:days_back]

            # Load logs from each date until we hit size limit
            for date in dates_to_load:
                if total_size_kb >= max_size_kb:
                    break  # Size limit reached

                log_path = LogService.get_log_file_path(service, date)
                if not log_path:
                    continue

                file_size_kb = os.path.getsize(log_path) / 1024  # KB

                # Skip empty files
                if file_size_kb == 0:
                    continue

                # Read and filter FIRST, then check size
                content = LogService.read_log_file(log_path)

                # If file is large (>100KB), filter to errors/warnings only
                if file_size_kb > 100:
                    content = LogService.filter_errors_warnings(content)

                # Now check if filtered content fits
                content_size_kb = len(content) / 1024
                if total_size_kb + content_size_kb < max_size_kb:
                    # Store with filename as key
                    log_filename = os.path.basename(log_path)
                    raw_logs[log_filename] = content
                    source_filenames.append(log_filename)  # Track source files
                    total_size_kb += content_size_kb

        # NEW: Preprocess the raw logs into intelligent summary
        if raw_logs:
            preprocessed = LogService.preprocess_logs(raw_logs, user_query=user_message)

            # Return as single summary entry with clear labeling
            # Include source files in the summary header
            date_range_info = ""
            if source_filenames:
                # Extract dates from filenames and show range
                dates_in_logs = set()
                for fn in source_filenames:
                    # Extract date: service-YYYYMMDD.log
                    parts = fn.replace('.log', '').split('-')
                    if len(parts) >= 2 and len(parts[-1]) == 8:
                        dates_in_logs.add(parts[-1])

                if dates_in_logs:
                    sorted_dates = sorted(dates_in_logs)
                    earliest = sorted_dates[0]
                    latest = sorted_dates[-1]

                    # Format dates nicely: YYYYMMDD -> MMM DD
                    try:
                        earliest_fmt = datetime.strptime(earliest, '%Y%m%d').strftime('%b %d')
                        latest_fmt = datetime.strptime(latest, '%Y%m%d').strftime('%b %d')
                        if earliest == latest:
                            date_range_info = f"Date: {latest_fmt}"
                        else:
                            date_range_info = f"Date Range: {earliest_fmt} - {latest_fmt}"
                    except:
                        pass

            sources_text = f"Source files: {', '.join(source_filenames)}" if source_filenames else ""
            header_parts = [p for p in [date_range_info, sources_text] if p]
            header = '\n'.join(header_parts)

            final_summary = f"{header}\n\n{preprocessed}" if header else preprocessed

            return {
                'ANALYZED_LOGS.txt': final_summary
            }, source_filenames

        return {}, []
    
    @staticmethod
    def search_logs(
        query: str,
        service: Optional[str] = None,
        date: Optional[str] = None,
        max_results: int = 50
    ) -> List[Dict]:
        """
        Search log files for a query string.
        Returns list of matching lines with context.
        """
        results = []
        
        # Determine which files to search
        if service and date:
            log_files = [LogService.get_log_file_path(service, date)]
        elif service:
            # Search today and yesterday for this service
            today = datetime.utcnow().strftime('%Y%m%d')
            yesterday = (datetime.utcnow() - timedelta(days=1)).strftime('%Y%m%d')
            log_files = [
                LogService.get_log_file_path(service, today),
                LogService.get_log_file_path(service, yesterday)
            ]
        else:
            # Search all recent logs
            log_files = []
            for service_name in LogService.KEYWORD_MAP.keys():
                today = datetime.utcnow().strftime('%Y%m%d')
                path = LogService.get_log_file_path(service_name, today)
                if path:
                    log_files.append(path)
        
        # Filter out None values
        log_files = [f for f in log_files if f]
        
        # Search each file
        query_lower = query.lower()
        for log_path in log_files:
            try:
                with open(log_path, 'r', encoding='utf-8', errors='ignore') as f:
                    for line_num, line in enumerate(f, 1):
                        if query_lower in line.lower():
                            results.append({
                                'file': os.path.basename(log_path),
                                'line_number': line_num,
                                'content': line.strip()
                            })
                            
                            if len(results) >= max_results:
                                return results
            except Exception:
                continue
        
        return results
