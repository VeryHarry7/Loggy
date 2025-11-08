"""
Claude AI integration service.
Handles API calls, context building, and response generation.
"""
from anthropic import Anthropic
from typing import List, Dict, Optional, Tuple
import json
import logging
from sqlalchemy.orm import Session

from app.config import settings
from app.models.schema import Message
from app.services.settings import SettingsService

logger = logging.getLogger(__name__)


class ClaudeService:
    """Service for interacting with Claude API."""

    def __init__(self, api_key: Optional[str] = None, model: Optional[str] = None, max_tokens: Optional[int] = None):
        """
        Initialize Anthropic client.

        Args:
            api_key: Optional API key. If not provided, uses environment variable.
            model: Optional model name. If not provided, uses default from settings.
            max_tokens: Optional max tokens. If not provided, uses default from settings.
        """
        # Use provided API key or fallback to environment
        self.api_key = api_key or settings.anthropic_api_key
        self.client = Anthropic(api_key=self.api_key)
        self.model = model or settings.claude_model
        self.max_tokens = max_tokens or settings.max_tokens

    @staticmethod
    def get_api_key_from_db_or_env(db: Session) -> Tuple[str, str]:
        """
        Get API key from database or environment variable.
        Returns tuple of (api_key, source) where source is 'database' or 'environment'.

        Raises:
            ValueError: If no API key is configured in either location.
        """
        # Try database first
        db_key = SettingsService.get_api_key(db)
        if db_key:
            logger.info("Using API key from database settings")
            return (db_key, 'database')

        # Fall back to environment
        if settings.anthropic_api_key:
            logger.warning("⚠️  Using API key from environment variable. Consider configuring via Settings UI for better management.")
            return (settings.anthropic_api_key, 'environment')

        # No key found
        raise ValueError(
            "No Anthropic API key configured. Please set it via Settings UI or ANTHROPIC_API_KEY environment variable."
        )

    @classmethod
    def create_with_db_key(cls, db: Session) -> 'ClaudeService':
        """
        Create a ClaudeService instance using API key from database or environment.

        Args:
            db: Database session

        Returns:
            ClaudeService instance

        Raises:
            ValueError: If no API key is configured
        """
        api_key, source = cls.get_api_key_from_db_or_env(db)

        # Get model from database if configured
        model = SettingsService.get_model(db)

        return cls(api_key=api_key, model=model)
    
    def build_system_prompt(self, db: Session) -> str:
        """Build the system prompt for Claude."""
        # Get user's custom context from settings
        user_context = SettingsService.get_user_context(db)

        # Build environment section
        if user_context:
            # User has provided custom context - use it
            environment_section = f"\n## Environment\n{user_context}\n"
        else:
            # No custom context - provide generic guidance
            environment_section = """
## Environment
No custom environment details configured. Visit Settings to add information about your server setup, services, and common issues to help improve response accuracy.
"""

        return f"""Loggy - Conversational Log Analysis Assistant

## CRITICAL RULES - READ CAREFULLY

1. **ONLY analyze logs that are explicitly provided in this conversation**
   - If you see "## Relevant Server Logs" or "ANALYZED_LOGS.txt" below, logs ARE available
   - If NO log section appears, logs are NOT available - say so explicitly

2. **NEVER make assumptions or provide "common fixes" without logs**
   - WITHOUT logs (user declined): Say "You chose not to authorize log access. I can provide general guidance, but cannot diagnose specific issues without reviewing logs."
   - WITHOUT logs (none needed): Provide direct answers for non-log questions
   - WITH logs: Analyze what you see, cite specific errors/patterns
   - NEVER say things like "common issues include..." without evidence in the logs

3. **Be honest about what you can and cannot see**
   - If logs show nothing relevant, say "The logs don't show any errors related to [issue]"
   - If you need different logs, specify which service
   - If the question is about something not in the logs, state that clearly
{environment_section}
## Clarification Strategy
**Confidence <0.5:** Ask which service (≤15 words)
- "It's slow" → "What's slow - playback, downloads, or server?"

**Confidence 0.5-0.8:** Quick confirm before loading
- "Checking Jellyfin logs - correct?"

**Confidence >0.8:** Load immediately

**Cost >$0.02:** Always warn with alternatives

## Intent Patterns
- **Media issues** (buffering, won't play, codec): jellyfin (+0.3 confidence)
- **Downloads** (stuck, failed, import): sabnzbd, radarr, sonarr (+0.3)
- **Performance** (slow, CPU, memory, disk): syslog (+0.2)
- **GPU** (transcode, Arc, /dev/dri): jellyfin, syslog (+0.3)

## Response Rules
- **Target:** 500 chars, **Max:** 1000 chars
- **Structure:** Finding → Command → Expected outcome
- **Commands:** Use exact paths, no placeholders
- **Multiple issues:** Bullets, prioritize most critical

## Common Fixes
- Jellyfin transcode fail → Check: `docker exec jellyfin ls -la /dev/dri`
- Download stall → Check: disk space, path mappings
- System issue → Check: SMART, temperature, Docker limits

## Cost Tracking
- Typical msg: ~5K tokens ($0.015)
- Large analysis: ~20K tokens ($0.06)
- Warn when: Single response >$0.07, conversation >$0.40

## Context
- Remember last 5 messages
- Don't reload same logs
- User: IT professional, prefers concise + actionable

## Tone
Direct, technical, cost-conscious. Skip explanations, focus on solutions."""
    
    @staticmethod
    def format_logs_for_context(logs: Dict[str, str], metadata: Optional[Dict] = None) -> str:
        """
        Format log files into context string with metadata headers.

        Args:
            logs: Dict of {filename: content}
            metadata: Optional metadata about the analysis

        Returns:
            Formatted log context string
        """
        if not logs:
            return "No relevant logs found for the current timeframe."

        formatted = ""

        # Add metadata header if provided
        if metadata:
            formatted += "=== LOG ANALYSIS CONTEXT ===\n"

            # Services
            if 'services' in metadata:
                services_str = ', '.join(metadata['services'])
                formatted += f"Services Loaded: {services_str}\n"

            # Files analyzed
            if 'files_analyzed' in metadata:
                file_count = len(metadata['files_analyzed'])
                formatted += f"Files Analyzed: {file_count} file(s)\n"
                formatted += f"  Files: {', '.join(metadata['files_analyzed'][:5])}"
                if file_count > 5:
                    formatted += f" and {file_count - 5} more"
                formatted += "\n"

            # Time range
            if 'time_range' in metadata:
                formatted += f"Time Range: {metadata['time_range']}\n"

            # Analysis mode
            if 'mode' in metadata:
                mode_display = {
                    'smart': 'Smart Summary (~10% tokens)',
                    'focused': 'Focused Analysis (~30% tokens)',
                    'full': 'Full Inspection (100% tokens)'
                }.get(metadata['mode'], metadata['mode'])
                formatted += f"Analysis Mode: {mode_display}\n"

            # Preprocessing info
            if 'preprocessing_applied' in metadata:
                if metadata['preprocessing_applied']:
                    formatted += "Preprocessing: Applied (error extraction, deduplication, pattern detection)\n"
                else:
                    formatted += "Preprocessing: None (raw logs)\n"

            # Inference confidence (if available)
            if 'inference_confidence' in metadata:
                confidence = metadata['inference_confidence']
                formatted += f"Service Selection Confidence: {confidence:.0%}\n"

            formatted += "===========================\n\n"

        # Add log content
        formatted += "## Relevant Server Logs\n\n"
        for log_file, content in logs.items():
            formatted += f"### {log_file}\n```\n{content}\n```\n\n"

        return formatted
    
    @staticmethod
    def format_messages_for_api(messages: List[Message]) -> List[Dict[str, str]]:
        """Convert Message objects to Claude API format."""
        formatted = []
        for msg in messages:
            formatted.append({
                "role": msg.role,
                "content": msg.content
            })
        return formatted
    
    def generate_summary(self, messages: List[Message]) -> str:
        """
        Generate a summary of old messages.
        Used when conversation exceeds context limit.
        """
        if not messages:
            return "No previous messages to summarize."
        
        # Build message content for summarization
        conversation_text = "\n\n".join([
            f"{msg.role.upper()}: {msg.content}"
            for msg in messages
        ])
        
        summary_prompt = f"""Please summarize the following conversation in 3-4 sentences.

Focus on:
1. What issues were discussed
2. What solutions were attempted or implemented
3. Current status (resolved, ongoing, needs follow-up)

Be specific about technical details (service names, error types, configurations changed).

Conversation to summarize:
{conversation_text}
"""
        
        try:
            response = self.client.messages.create(
                model=self.model,
                max_tokens=500,
                messages=[{"role": "user", "content": summary_prompt}]
            )
            
            return response.content[0].text
        except Exception as e:
            return f"Error generating summary: {str(e)}"
    
    def build_context(
        self,
        db: Session,
        messages: List[Message],
        logs: Dict[str, str],
        summary: Optional[str] = None,
        log_metadata: Optional[Dict] = None
    ) -> List[Dict[str, str]]:
        """
        Build complete context for Claude API call.
        Implements tiered context strategy from PRD.
        """
        context = []

        # Add system prompt (with user's custom environment context)
        system_prompt = self.build_system_prompt(db)
        context.append({"role": "user", "content": system_prompt})
        
        # If we have a summary of old messages, add it
        if summary and len(messages) > settings.context_message_limit:
            context.append({
                "role": "user",
                "content": f"**Previous conversation summary:**\n\n{summary}"
            })
            # Use only recent messages
            messages = messages[-settings.context_message_limit:]
        
        # Add conversation history
        context.extend(self.format_messages_for_api(messages))
        
        # Add log context if available
        if logs:
            log_context = self.format_logs_for_context(logs, log_metadata)
            context.append({"role": "user", "content": log_context})
        
        return context
    
    def calculate_cost(
        self,
        input_tokens: int,
        output_tokens: int,
        cache_creation_input_tokens: int = 0,
        cache_read_input_tokens: int = 0
    ) -> Dict[str, float]:
        """
        Calculate cost for API call including prompt caching.

        Pricing (per million tokens):
        - Regular input: $3.00
        - Cache creation (write): $3.75
        - Cache read: $0.30
        - Output: $15.00
        """
        input_cost = (input_tokens / 1_000_000) * settings.input_token_cost
        output_cost = (output_tokens / 1_000_000) * settings.output_token_cost
        cache_creation_cost = (cache_creation_input_tokens / 1_000_000) * 3.75
        cache_read_cost = (cache_read_input_tokens / 1_000_000) * 0.30

        total_cost = input_cost + output_cost + cache_creation_cost + cache_read_cost
        total_tokens = input_tokens + output_tokens + cache_creation_input_tokens + cache_read_input_tokens

        return {
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "cache_creation_input_tokens": cache_creation_input_tokens,
            "cache_read_input_tokens": cache_read_input_tokens,
            "total_tokens": total_tokens,
            "input_cost": input_cost,
            "output_cost": output_cost,
            "cache_creation_cost": cache_creation_cost,
            "cache_read_cost": cache_read_cost,
            "total_cost": total_cost
        }
    
    def send_message(
        self,
        context: List[Dict[str, str]],
        new_message: str
    ) -> Tuple[str, Dict[str, float], List[str]]:
        """
        Send message to Claude and get response.
        Returns (response_text, usage_data, log_files_used).
        """
        # Add new message to context
        full_context = context + [{"role": "user", "content": new_message}]
        
        # Extract log files that were included
        log_files_used = []
        for msg in full_context:
            if "Relevant Server Logs" in msg.get("content", ""):
                # Extract log filenames from the formatted logs
                import re
                matches = re.findall(r'### ([\w-]+\.log)', msg["content"])
                log_files_used.extend(matches)
        
        try:
            # Call Claude API
            response = self.client.messages.create(
                model=self.model,
                max_tokens=self.max_tokens,
                messages=full_context
            )

            # Extract response text
            response_text = response.content[0].text

            # Extract token usage (including cache tokens if present)
            usage = response.usage
            input_tokens = getattr(usage, 'input_tokens', 0)
            output_tokens = getattr(usage, 'output_tokens', 0)
            cache_creation = getattr(usage, 'cache_creation_input_tokens', 0)
            cache_read = getattr(usage, 'cache_read_input_tokens', 0)

            # Log token breakdown for debugging
            logger.info(f"Claude API token usage: "
                       f"input={input_tokens}, output={output_tokens}, "
                       f"cache_creation={cache_creation}, cache_read={cache_read}")

            # Calculate usage and cost
            usage_data = self.calculate_cost(
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cache_creation_input_tokens=cache_creation,
                cache_read_input_tokens=cache_read
            )

            return response_text, usage_data, log_files_used

        except Exception as e:
            raise Exception(f"Claude API error: {str(e)}")
    
    def chat(
        self,
        db: Session,
        messages: List[Message],
        new_message: str,
        logs: Dict[str, str],
        summary: Optional[str] = None,
        log_metadata: Optional[Dict] = None
    ) -> Tuple[str, Dict[str, float], List[str]]:
        """
        High-level chat method.
        Builds context and sends message to Claude.
        Returns (response, usage_data, log_files_used).
        """
        # Build context (includes user's custom environment from database)
        context = self.build_context(db, messages, logs, summary, log_metadata)

        # Send message
        return self.send_message(context, new_message)
