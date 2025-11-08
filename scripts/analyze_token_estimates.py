#!/usr/bin/env python3
"""
Token Estimation Analysis Script

Analyzes historical message data to compare estimated vs actual token usage
and costs, identifying patterns to improve estimation algorithms.
"""

import sqlite3
import json
import statistics
from typing import List, Dict, Tuple
from datetime import datetime

# Current estimation constants (from app/utils/cost_estimation.py)
KB_TO_TOKENS_RATIO = 3  # 1KB ≈ 3 tokens (rough approximation)
INPUT_OUTPUT_SPLIT = 0.8  # 80% input, 20% output assumption
INPUT_TOKEN_COST_PER_MILLION = 3.00  # $3/M
OUTPUT_TOKEN_COST_PER_MILLION = 15.00  # $15/M
BLENDED_COST_PER_MILLION = 5.4  # Weighted average

def estimate_tokens_from_kb(size_kb: float) -> int:
    """Estimate total tokens from KB size."""
    return int(size_kb * KB_TO_TOKENS_RATIO)

def estimate_cost_from_kb(size_kb: float) -> float:
    """Estimate cost from KB size using blended rate."""
    total_tokens = estimate_tokens_from_kb(size_kb)
    return (total_tokens / 1_000_000) * BLENDED_COST_PER_MILLION


class TokenAnalyzer:
    def __init__(self, db_path='/workspace/data/conversations.db'):
        self.conn = sqlite3.connect(db_path)
        self.cursor = self.conn.cursor()

    def close(self):
        self.conn.close()

    def calculate_kb_from_content(self, content: str) -> float:
        """Calculate size in KB from content string."""
        return len(content.encode('utf-8')) / 1024

    def get_log_file_count(self, log_files_json: str) -> int:
        """Extract log file count from JSON string."""
        if not log_files_json or log_files_json == '[]':
            return 0
        try:
            return len(json.loads(log_files_json))
        except:
            return 0

    def calculate_actual_cost(self, input_tokens: int, output_tokens: int,
                            cache_creation: int, cache_read: int) -> float:
        """
        Calculate actual cost using Anthropic's pricing.

        Pricing per million tokens:
        - Regular input: $3.00
        - Cache creation (write): $3.75
        - Cache read: $0.30
        - Output: $15.00
        """
        cost = (
            (input_tokens / 1_000_000) * 3.00 +
            (cache_creation / 1_000_000) * 3.75 +
            (cache_read / 1_000_000) * 0.30 +
            (output_tokens / 1_000_000) * 15.00
        )
        return cost

    def get_all_messages_with_logs(self) -> List[Dict]:
        """Retrieve all assistant messages that included log files."""
        self.cursor.execute('''
            SELECT
                m.id,
                m.conversation_id,
                m.content,
                m.input_tokens,
                m.output_tokens,
                m.cache_creation_input_tokens,
                m.cache_read_input_tokens,
                m.cost,
                m.log_files_included,
                LENGTH(m.content) as content_bytes
            FROM messages m
            WHERE m.role = 'assistant'
                AND m.log_files_included IS NOT NULL
                AND m.log_files_included != '[]'
                AND m.output_tokens > 0
            ORDER BY m.id
        ''')

        messages = []
        for row in self.cursor.fetchall():
            msg_id, conv_id, content, input_tok, output_tok, cache_create, cache_read, cost, logs, content_bytes = row

            # Calculate content size in KB
            content_kb = content_bytes / 1024

            # Get log file count
            log_count = self.get_log_file_count(logs)

            # Calculate estimated cost using current algorithm
            estimated_cost = estimate_cost_from_kb(content_kb)

            # Calculate actual cost (verify against stored cost)
            calculated_actual_cost = self.calculate_actual_cost(
                input_tok, output_tok, cache_create, cache_read
            )

            # Calculate cache efficiency
            total_input = input_tok + cache_create + cache_read
            cache_hit_rate = (cache_read / total_input * 100) if total_input > 0 else 0

            # Calculate error
            error = estimated_cost - calculated_actual_cost
            error_pct = (error / calculated_actual_cost * 100) if calculated_actual_cost > 0 else 0

            messages.append({
                'id': msg_id,
                'conversation_id': conv_id,
                'content_kb': content_kb,
                'log_count': log_count,
                'input_tokens': input_tok,
                'output_tokens': output_tok,
                'cache_creation': cache_create,
                'cache_read': cache_read,
                'total_tokens': input_tok + output_tok + cache_create + cache_read,
                'stored_cost': cost,
                'calculated_actual_cost': calculated_actual_cost,
                'estimated_cost': estimated_cost,
                'error': error,
                'error_pct': error_pct,
                'cache_hit_rate': cache_hit_rate,
                'tokens_per_kb': (input_tok + output_tok + cache_create + cache_read) / content_kb if content_kb > 0 else 0
            })

        return messages

    def analyze_by_log_count(self, messages: List[Dict]) -> Dict:
        """Analyze patterns grouped by number of log files."""
        by_log_count = {}

        for msg in messages:
            count = msg['log_count']
            if count not in by_log_count:
                by_log_count[count] = []
            by_log_count[count].append(msg)

        analysis = {}
        for count, msgs in sorted(by_log_count.items()):
            errors = [m['error_pct'] for m in msgs]
            cache_rates = [m['cache_hit_rate'] for m in msgs]
            tokens_per_kb = [m['tokens_per_kb'] for m in msgs]

            analysis[count] = {
                'message_count': len(msgs),
                'avg_error_pct': statistics.mean(errors),
                'median_error_pct': statistics.median(errors),
                'avg_cache_hit_rate': statistics.mean(cache_rates),
                'avg_tokens_per_kb': statistics.mean(tokens_per_kb),
                'avg_actual_cost': statistics.mean([m['calculated_actual_cost'] for m in msgs]),
                'avg_estimated_cost': statistics.mean([m['estimated_cost'] for m in msgs])
            }

        return analysis

    def analyze_cache_impact(self, messages: List[Dict]) -> Dict:
        """Analyze the impact of prompt caching on costs."""
        total_messages = len(messages)
        messages_with_cache = [m for m in messages if m['cache_read'] > 0]
        messages_without_cache = [m for m in messages if m['cache_read'] == 0]

        return {
            'total_messages': total_messages,
            'with_cache_count': len(messages_with_cache),
            'without_cache_count': len(messages_without_cache),
            'cache_usage_pct': (len(messages_with_cache) / total_messages * 100) if total_messages > 0 else 0,
            'avg_cache_hit_rate': statistics.mean([m['cache_hit_rate'] for m in messages_with_cache]) if messages_with_cache else 0,
            'avg_cost_with_cache': statistics.mean([m['calculated_actual_cost'] for m in messages_with_cache]) if messages_with_cache else 0,
            'avg_cost_without_cache': statistics.mean([m['calculated_actual_cost'] for m in messages_without_cache]) if messages_without_cache else 0,
            'avg_error_with_cache': statistics.mean([m['error_pct'] for m in messages_with_cache]) if messages_with_cache else 0,
            'avg_error_without_cache': statistics.mean([m['error_pct'] for m in messages_without_cache]) if messages_without_cache else 0,
        }

    def generate_recommendations(self, messages: List[Dict], by_log_count: Dict, cache_analysis: Dict) -> List[str]:
        """Generate recommendations for improving estimation algorithm."""
        recommendations = []

        # Overall accuracy
        avg_error = statistics.mean([m['error_pct'] for m in messages])
        if abs(avg_error) > 20:
            recommendations.append(
                f"⚠️  Current estimation has {avg_error:+.1f}% average error. "
                "Consider adjusting base estimation formula."
            )

        # Tokens per KB analysis
        avg_tokens_per_kb = statistics.mean([m['tokens_per_kb'] for m in messages if m['tokens_per_kb'] > 0])
        current_ratio = KB_TO_TOKENS_RATIO
        if abs(avg_tokens_per_kb - current_ratio) > 1:
            recommendations.append(
                f"📊 Actual average is {avg_tokens_per_kb:.1f} tokens/KB, "
                f"but current ratio is {current_ratio}. Consider updating KB_TO_TOKENS_RATIO to {avg_tokens_per_kb:.1f}."
            )

        # Cache impact
        if cache_analysis['cache_usage_pct'] > 50:
            recommendations.append(
                f"🔄 {cache_analysis['cache_usage_pct']:.1f}% of messages use prompt caching, "
                f"with {cache_analysis['avg_cache_hit_rate']:.1f}% average cache hit rate. "
                "Consider factoring estimated cache efficiency into cost predictions."
            )

        # Log count patterns
        if len(by_log_count) > 1:
            # Find pattern of error vs log count
            log_counts = sorted(by_log_count.keys())
            errors_by_count = [by_log_count[c]['avg_error_pct'] for c in log_counts]

            if max(errors_by_count) - min(errors_by_count) > 30:
                recommendations.append(
                    "📁 Estimation error varies significantly by log file count. "
                    "Consider different estimation formulas based on number of log files."
                )

        # Confidence intervals
        error_std = statistics.stdev([m['error_pct'] for m in messages]) if len(messages) > 1 else 0
        if error_std > 25:
            recommendations.append(
                f"📉 High variability in estimation accuracy (std dev: {error_std:.1f}%). "
                "Consider showing confidence intervals rather than point estimates."
            )

        # Cost magnitude
        expensive_msgs = [m for m in messages if m['calculated_actual_cost'] > 0.20]
        if expensive_msgs:
            avg_error_expensive = statistics.mean([m['error_pct'] for m in expensive_msgs])
            recommendations.append(
                f"💰 For expensive requests (>${0.20:.2f}), average error is {avg_error_expensive:+.1f}%. "
                "Consider special handling for large log analysis requests."
            )

        return recommendations

    def print_summary(self):
        """Print comprehensive analysis summary."""
        print("=" * 100)
        print("TOKEN ESTIMATION ANALYSIS REPORT")
        print("=" * 100)
        print(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print()

        # Get all messages
        messages = self.get_all_messages_with_logs()

        if not messages:
            print("❌ No messages with log files found in database.")
            return

        print(f"📊 Analyzed {len(messages)} assistant messages with log files")
        print()

        # Overall statistics
        print("=" * 100)
        print("OVERALL STATISTICS")
        print("=" * 100)

        total_estimated = sum(m['estimated_cost'] for m in messages)
        total_actual = sum(m['calculated_actual_cost'] for m in messages)
        total_error = total_estimated - total_actual
        total_error_pct = (total_error / total_actual * 100) if total_actual > 0 else 0

        avg_error_pct = statistics.mean([m['error_pct'] for m in messages])
        median_error_pct = statistics.median([m['error_pct'] for m in messages])
        error_std = statistics.stdev([m['error_pct'] for m in messages]) if len(messages) > 1 else 0

        print(f"Total Estimated Cost:     ${total_estimated:.4f}")
        print(f"Total Actual Cost:        ${total_actual:.4f}")
        print(f"Total Error:              ${total_error:+.4f} ({total_error_pct:+.1f}%)")
        print()
        print(f"Average Error per Message: {avg_error_pct:+.1f}%")
        print(f"Median Error per Message:  {median_error_pct:+.1f}%")
        print(f"Error Std Deviation:       {error_std:.1f}%")
        print()

        # Current algorithm parameters
        print("=" * 100)
        print("CURRENT ESTIMATION PARAMETERS")
        print("=" * 100)
        print(f"KB to Tokens Ratio:        {KB_TO_TOKENS_RATIO}")
        print(f"Input/Output Split:        {INPUT_OUTPUT_SPLIT:.0%} input / {1-INPUT_OUTPUT_SPLIT:.0%} output")
        print(f"Input Cost (per M tokens): ${INPUT_TOKEN_COST_PER_MILLION}")
        print(f"Output Cost (per M tokens): ${OUTPUT_TOKEN_COST_PER_MILLION}")
        print(f"Blended Cost (per M tokens): ${BLENDED_COST_PER_MILLION}")
        print()

        # Actual observed values
        print("=" * 100)
        print("OBSERVED VALUES FROM DATA")
        print("=" * 100)

        avg_tokens_per_kb = statistics.mean([m['tokens_per_kb'] for m in messages if m['tokens_per_kb'] > 0])
        median_tokens_per_kb = statistics.median([m['tokens_per_kb'] for m in messages if m['tokens_per_kb'] > 0])

        # Calculate actual input/output split
        total_input_tokens = sum(m['input_tokens'] + m['cache_creation'] + m['cache_read'] for m in messages)
        total_output_tokens = sum(m['output_tokens'] for m in messages)
        actual_input_ratio = total_input_tokens / (total_input_tokens + total_output_tokens) if (total_input_tokens + total_output_tokens) > 0 else 0

        print(f"Average Tokens per KB:     {avg_tokens_per_kb:.2f}")
        print(f"Median Tokens per KB:      {median_tokens_per_kb:.2f}")
        print(f"Actual Input/Output Split: {actual_input_ratio:.0%} input / {1-actual_input_ratio:.0%} output")
        print()

        # Analysis by log file count
        print("=" * 100)
        print("ANALYSIS BY LOG FILE COUNT")
        print("=" * 100)

        by_log_count = self.analyze_by_log_count(messages)

        print(f"{'Log Files':<12} {'Messages':<10} {'Avg Error':<12} {'Cache Hit %':<12} {'Tokens/KB':<12} {'Avg Cost':<12}")
        print("-" * 100)
        for count, analysis in sorted(by_log_count.items()):
            print(f"{count:<12} {analysis['message_count']:<10} "
                  f"{analysis['avg_error_pct']:+.1f}%{'':<7} "
                  f"{analysis['avg_cache_hit_rate']:.1f}%{'':<7} "
                  f"{analysis['avg_tokens_per_kb']:.1f}{'':<7} "
                  f"${analysis['avg_actual_cost']:.4f}")
        print()

        # Cache impact analysis
        print("=" * 100)
        print("PROMPT CACHING IMPACT")
        print("=" * 100)

        cache_analysis = self.analyze_cache_impact(messages)

        print(f"Messages Using Cache:      {cache_analysis['with_cache_count']} ({cache_analysis['cache_usage_pct']:.1f}%)")
        print(f"Messages Without Cache:    {cache_analysis['without_cache_count']}")
        print(f"Average Cache Hit Rate:    {cache_analysis['avg_cache_hit_rate']:.1f}%")
        print()
        print(f"Avg Cost WITH Cache:       ${cache_analysis['avg_cost_with_cache']:.4f}")
        print(f"Avg Cost WITHOUT Cache:    ${cache_analysis['avg_cost_without_cache']:.4f}")
        print(f"Cache Cost Savings:        {(1 - cache_analysis['avg_cost_with_cache']/cache_analysis['avg_cost_without_cache'])*100:.1f}%" if cache_analysis['avg_cost_without_cache'] > 0 else "N/A")
        print()
        print(f"Avg Error WITH Cache:      {cache_analysis['avg_error_with_cache']:+.1f}%")
        print(f"Avg Error WITHOUT Cache:   {cache_analysis['avg_error_without_cache']:+.1f}%")
        print()

        # Top 5 most inaccurate estimates
        print("=" * 100)
        print("TOP 5 MOST INACCURATE ESTIMATES")
        print("=" * 100)

        worst = sorted(messages, key=lambda m: abs(m['error_pct']), reverse=True)[:5]
        print(f"{'Msg ID':<10} {'Conv ID':<10} {'KB':<10} {'Logs':<8} {'Estimated':<12} {'Actual':<12} {'Error':<12}")
        print("-" * 100)
        for msg in worst:
            print(f"{msg['id']:<10} {msg['conversation_id']:<10} "
                  f"{msg['content_kb']:.1f}{'':<6} "
                  f"{msg['log_count']:<8} "
                  f"${msg['estimated_cost']:.4f}{'':<4} "
                  f"${msg['calculated_actual_cost']:.4f}{'':<4} "
                  f"{msg['error_pct']:+.1f}%")
        print()

        # Recommendations
        print("=" * 100)
        print("RECOMMENDATIONS")
        print("=" * 100)

        recommendations = self.generate_recommendations(messages, by_log_count, cache_analysis)
        for i, rec in enumerate(recommendations, 1):
            print(f"{i}. {rec}")
            print()

        print("=" * 100)
        print("PROPOSED IMPROVEMENTS")
        print("=" * 100)
        print()
        print("1. Update KB_TO_TOKENS_RATIO:")
        print(f"   Current: {KB_TO_TOKENS_RATIO}")
        print(f"   Suggested: {avg_tokens_per_kb:.1f}")
        print()
        print("2. Factor in Cache Efficiency:")
        print(f"   Apply {cache_analysis['avg_cache_hit_rate']:.0f}% average cache benefit for multi-log requests")
        print()
        print("3. Add Confidence Intervals:")
        print(f"   Show ± {error_std:.0f}% range around estimates")
        print()
        print("4. Special Handling by Log Count:")
        print("   Consider different formulas for 1-log vs multi-log requests")
        print()
        print("=" * 100)


def main():
    """Run the analysis."""
    analyzer = TokenAnalyzer()
    try:
        analyzer.print_summary()
    finally:
        analyzer.close()


if __name__ == '__main__':
    main()
