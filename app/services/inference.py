"""
AI-powered inference service for intelligent log selection.
Uses Claude Haiku to identify which services and time ranges to analyze.
"""
from anthropic import Anthropic
from typing import List, Dict, Optional
from dataclasses import dataclass
from enum import Enum
import json
import logging

from app.config import settings
from app.models.schema import Message

logger = logging.getLogger(__name__)


class AnalysisMode(Enum):
    """Analysis depth modes for log processing."""
    SMART_SUMMARY = "smart"      # ~10% of original, preprocessed
    FOCUSED = "focused"           # ~30%, specific timeframe/service
    FULL_INSPECTION = "full"      # 100%, complete logs


@dataclass
class InferenceResult:
    """Result from intent analysis."""
    services: List[str]
    confidence: float
    time_range_days: int
    analysis_mode: AnalysisMode
    needs_clarification: bool
    clarification_question: Optional[str]
    estimated_cost: float
    reasoning: str  # Why these services were selected


class HaikuUnavailableError(Exception):
    """Raised when Haiku API is unavailable."""
    pass


class InferenceService:
    """Service for AI-powered intent analysis and service selection."""

    # Available services that can be monitored
    AVAILABLE_SERVICES = [
        'jellyfin', 'sabnzbd', 'radarr', 'sonarr', 'prowlarr',
        'jellyseerr', 'syslog', 'nginx', 'docker', 'llama'
    ]

    # Haiku model for cost-efficient inference
    HAIKU_MODEL = "claude-3-5-haiku-20241022"

    # Token costs for Haiku (per million tokens)
    HAIKU_INPUT_COST = 1.00   # $1.00 per 1M input tokens
    HAIKU_OUTPUT_COST = 5.00  # $5.00 per 1M output tokens

    def __init__(self, available_services: Optional[List[str]] = None, service_descriptions: Optional[Dict[str, str]] = None):
        """
        Initialize Anthropic client for Haiku.

        Args:
            available_services: List of service names to consider for inference.
                              If None, uses default AVAILABLE_SERVICES.
            service_descriptions: Optional dict mapping service names to descriptions.
                                If None, uses hardcoded descriptions for known services.
        """
        self.client = Anthropic(api_key=settings.anthropic_api_key)
        self.available_services = available_services if available_services is not None else self.AVAILABLE_SERVICES
        self.service_descriptions = service_descriptions if service_descriptions is not None else {}

    def _build_service_descriptions(self) -> str:
        """
        Build service descriptions section for the prompt.

        Returns:
            Formatted string with service descriptions
        """
        # Hardcoded fallback descriptions for known services
        fallback_descriptions = {
            'jellyfin': 'Media server (playback, transcoding, streaming)',
            'sabnzbd': 'Usenet downloader',
            'radarr': 'Movie management/automation',
            'sonarr': 'TV series management/automation',
            'prowlarr': 'Indexer manager',
            'jellyseerr': 'Media request management',
            'syslog': 'System logs (disk, array, hardware, boot)',
            'nginx': 'Web server/reverse proxy',
            'docker': 'Container management',
            'llama': 'Local LLM inference'
        }

        descriptions = []
        for service in self.available_services:
            # Use database description if available, otherwise fallback
            desc = self.service_descriptions.get(service) or fallback_descriptions.get(service) or "Custom service/container"
            descriptions.append(f"- {service}: {desc}")

        return '\n'.join(descriptions)

    def build_inference_prompt(self, user_message: str, conversation_history: List[Message]) -> str:
        """
        Build the prompt for Haiku to analyze intent.

        Args:
            user_message: Current user query
            conversation_history: Recent conversation messages for context

        Returns:
            Formatted prompt for intent analysis
        """
        # Build conversation context (last 3 messages)
        context = ""
        if conversation_history:
            recent = conversation_history[-3:]
            context = "\n".join([
                f"{msg.role.upper()}: {msg.content[:200]}"  # Limit to 200 chars each
                for msg in recent
            ])

        prompt = f"""You are an intent analyzer for a log analysis system. Analyze the user's query and determine:

1. Which services to load logs from
2. How confident you are (0.0-1.0)
3. Time range needed (days back)
4. Analysis depth (smart/focused/full)
5. Whether clarification is needed

## Available Services
{', '.join(self.available_services)}

## Service Descriptions
{self._build_service_descriptions()}

## Conversation Context
{context if context else "No previous context"}

## Current Query
USER: {user_message}

## Intent Patterns
- Media playback issues → jellyfin (+0.3 confidence)
- Download problems → sabnzbd, radarr, sonarr (+0.3)
- System/hardware issues → syslog (+0.2)
- GPU/transcoding → jellyfin, syslog (+0.3)
- Network issues → nginx, syslog (+0.2)

## Analysis Modes
- smart: Default, preprocessed summary (~10% tokens)
- focused: Specific timeframe/service (~30% tokens)
- full: Complete logs when user requests "full analysis" or "complete logs"

## Time Range Guidelines
- "recently", "now", "today" → 1 day
- "yesterday" → 2 days
- "last few days", "this week" → 3 days
- "last week" → 7 days
- No time mentioned → 1 day (default)

## Confidence Thresholds
- >0.8: High confidence, load immediately
- 0.5-0.8: Medium, ask quick confirmation
- <0.5: Low, need clarification

## Response Format (JSON only)
{{
    "services": ["service1", "service2"],
    "confidence": 0.85,
    "time_range_days": 3,
    "analysis_mode": "smart",
    "needs_clarification": false,
    "clarification_question": null,
    "reasoning": "User mentioned buffering and Jellyfin, requesting last 3 days"
}}

## Examples

Query: "Why is Jellyfin buffering during playback?"
{{
    "services": ["jellyfin"],
    "confidence": 0.95,
    "time_range_days": 1,
    "analysis_mode": "smart",
    "needs_clarification": false,
    "clarification_question": null,
    "reasoning": "Clear Jellyfin playback issue, recent problem"
}}

Query: "Downloads keep failing"
{{
    "services": ["radarr", "sonarr", "prowlarr"],
    "confidence": 0.65,
    "time_range_days": 3,
    "analysis_mode": "smart",
    "needs_clarification": true,
    "clarification_question": "Which download services should I check?",
    "reasoning": "Download issue but unclear which specific service"
}}

Query: "Something is slow"
{{
    "services": [],
    "confidence": 0.3,
    "time_range_days": 1,
    "analysis_mode": "smart",
    "needs_clarification": true,
    "clarification_question": "What component is slow?",
    "reasoning": "Too vague, need specifics"
}}

Query: "Analyze yesterday's Jellyfin logs completely"
{{
    "services": ["jellyfin"],
    "confidence": 0.99,
    "time_range_days": 2,
    "analysis_mode": "full",
    "needs_clarification": false,
    "clarification_question": null,
    "reasoning": "Explicit request for full analysis of specific service and timeframe"
}}

Respond with ONLY valid JSON, no other text."""

        return prompt

    def analyze_intent(
        self,
        user_message: str,
        conversation_history: Optional[List[Message]] = None
    ) -> InferenceResult:
        """
        Analyze user intent to determine which services to load.

        Args:
            user_message: The user's query
            conversation_history: Recent messages for context

        Returns:
            InferenceResult with service selection and confidence

        Raises:
            HaikuUnavailableError: If Haiku API is unavailable
        """
        if conversation_history is None:
            conversation_history = []

        # Build prompt
        prompt = self.build_inference_prompt(user_message, conversation_history)

        try:
            # Call Haiku API
            response = self.client.messages.create(
                model=self.HAIKU_MODEL,
                max_tokens=500,  # Small response needed
                messages=[{"role": "user", "content": prompt}]
            )

            # Parse JSON response
            response_text = response.content[0].text.strip()

            # Remove markdown code blocks if present
            if response_text.startswith("```json"):
                response_text = response_text[7:]
            if response_text.startswith("```"):
                response_text = response_text[3:]
            if response_text.endswith("```"):
                response_text = response_text[:-3]
            response_text = response_text.strip()

            result_dict = json.loads(response_text)

            # Calculate actual cost
            input_tokens = response.usage.input_tokens
            output_tokens = response.usage.output_tokens
            estimated_cost = (
                (input_tokens / 1_000_000) * self.HAIKU_INPUT_COST +
                (output_tokens / 1_000_000) * self.HAIKU_OUTPUT_COST
            )

            # Validate services against configured/available services
            valid_services = [
                s for s in result_dict.get("services", [])
                if s in self.available_services
            ]

            # Create result object
            result = InferenceResult(
                services=valid_services,
                confidence=result_dict.get("confidence", 0.5),
                time_range_days=result_dict.get("time_range_days", 1),
                analysis_mode=AnalysisMode(result_dict.get("analysis_mode", "smart")),
                needs_clarification=result_dict.get("needs_clarification", False),
                clarification_question=result_dict.get("clarification_question"),
                estimated_cost=estimated_cost,
                reasoning=result_dict.get("reasoning", "")
            )

            logger.info(
                f"Inference result: services={result.services}, "
                f"confidence={result.confidence:.2f}, "
                f"cost=${result.estimated_cost:.6f}"
            )

            return result

        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse Haiku response: {e}")
            logger.error(f"Response was: {response_text}")
            raise HaikuUnavailableError(f"Invalid JSON response from Haiku: {e}")

        except Exception as e:
            logger.error(f"Haiku API error: {e}")
            raise HaikuUnavailableError(f"Failed to contact Haiku API: {e}")

    def should_auto_escalate(
        self,
        conversation_history: List[Message],
        current_confidence: float
    ) -> bool:
        """
        Determine if full analysis should be suggested.

        Suggests escalation if:
        - User has asked >3 follow-up questions
        - Confidence is consistently low (<0.6)
        - User explicitly frustrated (keywords)

        Args:
            conversation_history: Full conversation history
            current_confidence: Current inference confidence

        Returns:
            True if full analysis should be suggested
        """
        if len(conversation_history) < 6:  # Need at least 3 rounds
            return False

        # Count recent user messages (indicates extended troubleshooting)
        recent_user_messages = [
            msg for msg in conversation_history[-8:]
            if msg.role == "user"
        ]

        if len(recent_user_messages) >= 4:
            logger.info("Auto-escalation: Extended troubleshooting detected")
            return True

        # Check for frustration keywords
        frustration_keywords = ["still", "again", "keep", "won't", "can't", "doesn't work"]
        recent_text = " ".join([msg.content.lower() for msg in recent_user_messages[-3:]])

        if any(keyword in recent_text for keyword in frustration_keywords):
            logger.info("Auto-escalation: Frustration detected")
            return True

        # Low confidence pattern
        if current_confidence < 0.6:
            logger.info(f"Auto-escalation: Low confidence ({current_confidence:.2f})")
            return True

        return False
