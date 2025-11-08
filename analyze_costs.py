#!/usr/bin/env python3
"""
Cost analysis script for Loggy application.
Queries the SQLite database to extract real usage metrics.
Includes cost verification to compare estimates vs actuals.
"""
import sqlite3
import json
import os
import sys
from datetime import datetime
from pathlib import Path

# Add app directory to path to import shared utilities
sys.path.insert(0, '/workspace')
from app.utils.cost_estimation import (
    KB_TO_TOKENS_RATIO,
    INPUT_TOKEN_COST_PER_MILLION,
    OUTPUT_TOKEN_COST_PER_MILLION,
    INPUT_OUTPUT_SPLIT,
    estimate_cost_from_tokens
)

# Database path
DB_PATH = "/workspace/data/conversations.db"

def analyze_costs():
    """Extract and analyze cost metrics from the database."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row  # Access columns by name
    cursor = conn.cursor()

    results = {}

    # 1. Overall conversation statistics
    cursor.execute("""
        SELECT
            COUNT(*) as total_conversations,
            COUNT(CASE WHEN is_archived = 1 THEN 1 END) as archived_count,
            COUNT(CASE WHEN total_cost > 0 THEN 1 END) as conversations_with_cost
        FROM conversations
    """)
    results['overview'] = dict(cursor.fetchone())

    # 2. Cost statistics (only conversations with cost > 0)
    cursor.execute("""
        SELECT
            ROUND(AVG(total_cost), 6) as avg_cost_per_conversation,
            ROUND(MIN(total_cost), 6) as min_cost,
            ROUND(MAX(total_cost), 6) as max_cost,
            ROUND(SUM(total_cost), 6) as total_spent,
            ROUND(AVG(total_tokens), 0) as avg_tokens_per_conversation
        FROM conversations
        WHERE total_cost > 0
    """)
    row = cursor.fetchone()
    results['cost_stats'] = dict(row) if row else {}

    # 3. Message-level statistics
    cursor.execute("""
        SELECT
            COUNT(*) as total_messages,
            ROUND(AVG(tokens_used), 0) as avg_tokens_per_message,
            ROUND(AVG(cost), 6) as avg_cost_per_message,
            ROUND(SUM(cost), 6) as total_message_cost
        FROM messages
        WHERE cost > 0
    """)
    row = cursor.fetchone()
    results['message_stats'] = dict(row) if row else {}

    # 4. Role breakdown (user vs assistant)
    cursor.execute("""
        SELECT
            role,
            COUNT(*) as count,
            ROUND(AVG(tokens_used), 0) as avg_tokens,
            ROUND(SUM(cost), 6) as total_cost
        FROM messages
        GROUP BY role
    """)
    results['by_role'] = [dict(row) for row in cursor.fetchall()]

    # 5. Top 10 most expensive conversations
    cursor.execute("""
        SELECT
            id,
            title,
            total_tokens,
            ROUND(total_cost, 6) as cost,
            (SELECT COUNT(*) FROM messages WHERE conversation_id = conversations.id) as message_count,
            created_at
        FROM conversations
        WHERE total_cost > 0
        ORDER BY total_cost DESC
        LIMIT 10
    """)
    results['top_expensive'] = [dict(row) for row in cursor.fetchall()]

    # 6. Cost distribution (histogram buckets)
    cursor.execute("""
        SELECT
            CASE
                WHEN total_cost = 0 THEN '$0'
                WHEN total_cost <= 0.01 THEN '$0-0.01'
                WHEN total_cost <= 0.05 THEN '$0.01-0.05'
                WHEN total_cost <= 0.10 THEN '$0.05-0.10'
                WHEN total_cost <= 0.20 THEN '$0.10-0.20'
                WHEN total_cost <= 0.50 THEN '$0.20-0.50'
                ELSE '$0.50+'
            END as cost_bucket,
            COUNT(*) as count
        FROM conversations
        GROUP BY cost_bucket
        ORDER BY MIN(total_cost)
    """)
    results['cost_distribution'] = [dict(row) for row in cursor.fetchall()]

    # 7. Log files usage analysis
    cursor.execute("""
        SELECT
            log_files_included,
            COUNT(*) as count
        FROM messages
        WHERE log_files_included IS NOT NULL
        AND log_files_included != '[]'
        LIMIT 20
    """)
    results['log_usage'] = [dict(row) for row in cursor.fetchall()]

    # 8. Recent activity (last 30 days)
    cursor.execute("""
        SELECT
            DATE(created_at) as date,
            COUNT(*) as conversations_created,
            ROUND(SUM(total_cost), 6) as daily_cost
        FROM conversations
        WHERE created_at >= datetime('now', '-30 days')
        GROUP BY DATE(created_at)
        ORDER BY date DESC
    """)
    results['recent_activity'] = [dict(row) for row in cursor.fetchall()]

    # 9. Monthly projection (based on recent data)
    cursor.execute("""
        SELECT
            COUNT(*) as conversations_last_30_days,
            ROUND(SUM(total_cost), 6) as cost_last_30_days
        FROM conversations
        WHERE created_at >= datetime('now', '-30 days')
    """)
    row = cursor.fetchone()
    if row:
        last_30_days = dict(row)
        results['monthly_projection'] = {
            'conversations_per_month': last_30_days['conversations_last_30_days'],
            'estimated_monthly_cost': last_30_days['cost_last_30_days']
        }

    # 10. Cost verification - Compare estimates vs actuals
    cursor.execute("""
        SELECT
            m.id,
            m.conversation_id,
            m.role,
            m.input_tokens,
            m.output_tokens,
            m.cache_creation_input_tokens,
            m.cache_read_input_tokens,
            m.tokens_used,
            m.cost,
            m.log_files_included,
            m.analysis_metadata
        FROM messages m
        WHERE m.cost > 0
        AND m.log_files_included IS NOT NULL
        AND m.log_files_included != '[]'
        ORDER BY m.id
    """)

    verification_data = []
    total_estimated_cost = 0
    total_actual_cost = 0
    total_messages = 0

    for row in cursor.fetchall():
        row_dict = dict(row)

        # Parse log files
        try:
            log_files = json.loads(row_dict['log_files_included'])
            if not log_files:
                continue

            # Get all token types
            total_tokens = row_dict['tokens_used']
            input_tok = row_dict['input_tokens']
            output_tok = row_dict['output_tokens']
            cache_creation = row_dict['cache_creation_input_tokens']
            cache_read = row_dict['cache_read_input_tokens']

            # Calculate what the estimate would have been (without cache knowledge)
            estimated_cost = estimate_cost_from_tokens(total_tokens)

            # Actual cost from API (including cache pricing)
            actual_cost = row_dict['cost']

            # Calculate actual cost breakdown with proper cache pricing
            actual_cost_calculated = (
                (input_tok / 1_000_000 * INPUT_TOKEN_COST_PER_MILLION) +
                (output_tok / 1_000_000 * OUTPUT_TOKEN_COST_PER_MILLION) +
                (cache_creation / 1_000_000 * 3.75) +
                (cache_read / 1_000_000 * 0.30)
            )

            # Calculate error
            error = actual_cost - estimated_cost
            error_pct = (error / actual_cost * 100) if actual_cost > 0 else 0

            verification_data.append({
                'message_id': row_dict['id'],
                'conversation_id': row_dict['conversation_id'],
                'tokens_used': total_tokens,
                'input_tokens': input_tok,
                'output_tokens': output_tok,
                'cache_creation_tokens': cache_creation,
                'cache_read_tokens': cache_read,
                'estimated_cost': round(estimated_cost, 6),
                'actual_cost': round(actual_cost, 6),
                'actual_cost_calculated': round(actual_cost_calculated, 6),
                'error': round(error, 6),
                'error_pct': round(error_pct, 2),
                'log_files_count': len(log_files)
            })

            total_estimated_cost += estimated_cost
            total_actual_cost += actual_cost
            total_messages += 1

        except (json.JSONDecodeError, KeyError, TypeError):
            continue

    # Calculate overall accuracy
    if total_messages > 0:
        avg_error = (total_actual_cost - total_estimated_cost) / total_messages
        avg_error_pct = ((total_actual_cost - total_estimated_cost) / total_actual_cost * 100) if total_actual_cost > 0 else 0

        results['cost_verification'] = {
            'messages_analyzed': total_messages,
            'total_estimated_cost': round(total_estimated_cost, 6),
            'total_actual_cost': round(total_actual_cost, 6),
            'total_error': round(total_actual_cost - total_estimated_cost, 6),
            'avg_error_per_message': round(avg_error, 6),
            'avg_error_pct': round(avg_error_pct, 2),
            'details': verification_data[:20]  # Show first 20 for report
        }

    conn.close()

    return results

def print_report(results):
    """Print a formatted report of the analysis."""
    print("\n" + "="*70)
    print("LOGGY COST ANALYSIS REPORT")
    print("="*70)
    print(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"Database: {DB_PATH}")
    print("="*70)

    # Overview
    print("\n📊 OVERVIEW")
    print("-" * 70)
    overview = results['overview']
    print(f"Total Conversations: {overview['total_conversations']}")
    print(f"  • Active: {overview['total_conversations'] - overview['archived_count']}")
    print(f"  • Archived: {overview['archived_count']}")
    print(f"  • With Cost Data: {overview['conversations_with_cost']}")

    # Cost Stats
    print("\n💰 COST STATISTICS")
    print("-" * 70)
    cost = results.get('cost_stats', {})
    if cost:
        print(f"Total Spent: ${cost.get('total_spent', 0):.6f}")
        print(f"Average per Conversation: ${cost.get('avg_cost_per_conversation', 0):.6f}")
        print(f"  • Minimum: ${cost.get('min_cost', 0):.6f}")
        print(f"  • Maximum: ${cost.get('max_cost', 0):.6f}")
        print(f"Average Tokens: {cost.get('avg_tokens_per_conversation', 0):.0f} tokens/conversation")

    # Message Stats
    print("\n📝 MESSAGE STATISTICS")
    print("-" * 70)
    msg = results.get('message_stats', {})
    if msg:
        print(f"Total Messages: {msg.get('total_messages', 0)}")
        print(f"Average Cost per Message: ${msg.get('avg_cost_per_message', 0):.6f}")
        print(f"Average Tokens per Message: {msg.get('avg_tokens_per_message', 0):.0f}")

    # By Role
    print("\n👥 BY ROLE")
    print("-" * 70)
    for role_data in results.get('by_role', []):
        print(f"{role_data['role'].upper()}:")
        print(f"  • Messages: {role_data['count']}")
        print(f"  • Avg Tokens: {role_data['avg_tokens']:.0f}")
        print(f"  • Total Cost: ${role_data['total_cost']:.6f}")

    # Cost Distribution
    print("\n📈 COST DISTRIBUTION")
    print("-" * 70)
    for bucket in results.get('cost_distribution', []):
        bar = "█" * min(int(bucket['count']), 50)
        print(f"{bucket['cost_bucket']:>12}: {bar} ({bucket['count']})")

    # Monthly Projection
    if 'monthly_projection' in results:
        print("\n📅 MONTHLY PROJECTION (Based on last 30 days)")
        print("-" * 70)
        proj = results['monthly_projection']
        print(f"Conversations per Month: {proj['conversations_per_month']}")
        print(f"Estimated Monthly Cost: ${proj['estimated_monthly_cost']:.6f}")

    # Top Expensive
    print("\n🔥 TOP 10 MOST EXPENSIVE CONVERSATIONS")
    print("-" * 70)
    for i, conv in enumerate(results.get('top_expensive', []), 1):
        print(f"{i:2d}. [{conv['id']:3d}] {conv['title'][:40]}")
        print(f"     Cost: ${conv['cost']:.6f} | Tokens: {conv['total_tokens']} | Messages: {conv['message_count']}")

    # Recent Activity
    print("\n📆 RECENT ACTIVITY (Last 30 Days)")
    print("-" * 70)
    for day in results.get('recent_activity', [])[:10]:  # Show last 10 days
        cost_display = f"${day['daily_cost']:.6f}" if day['daily_cost'] else "$0"
        print(f"{day['date']}: {day['conversations_created']} conversations | {cost_display}")

    # Cost Verification
    if 'cost_verification' in results:
        print("\n✅ COST VERIFICATION - Estimates vs Actuals")
        print("-" * 70)
        verify = results['cost_verification']
        print(f"Messages Analyzed: {verify['messages_analyzed']}")
        print(f"Total Estimated Cost: ${verify['total_estimated_cost']:.6f}")
        print(f"Total Actual Cost: ${verify['total_actual_cost']:.6f}")
        print(f"Total Error: ${verify['total_error']:.6f}")
        print(f"Average Error: ${verify['avg_error_per_message']:.6f} per message")
        print(f"Average Error %: {verify['avg_error_pct']:.2f}%")

        if verify['details']:
            print("\n📊 Sample Messages (First 10):")
            for i, detail in enumerate(verify['details'][:10], 1):
                print(f"\n  {i}. Message #{detail['message_id']} (Conv #{detail['conversation_id']})")
                print(f"     Total Tokens: {detail['tokens_used']:,}")
                print(f"     Token Breakdown:")
                print(f"       - Input (regular): {detail['input_tokens']:,} @ $3/M")
                print(f"       - Output: {detail['output_tokens']:,} @ $15/M")
                print(f"       - Cache Creation: {detail['cache_creation_tokens']:,} @ $3.75/M")
                print(f"       - Cache Read: {detail['cache_read_tokens']:,} @ $0.30/M")
                print(f"     Cost Analysis:")
                print(f"       - Estimated (no cache): ${detail['estimated_cost']:.6f}")
                print(f"       - Actual (with cache): ${detail['actual_cost']:.6f}")
                print(f"       - Error: ${detail['error']:.6f} ({detail['error_pct']:+.2f}%)")
                if detail['cache_read_tokens'] > 0 or detail['cache_creation_tokens'] > 0:
                    cache_savings = detail['estimated_cost'] - detail['actual_cost']
                    print(f"       - Cache Savings: ${cache_savings:.6f}")

    print("\n" + "="*70)
    print("END OF REPORT")
    print("="*70 + "\n")

if __name__ == "__main__":
    try:
        results = analyze_costs()
        print_report(results)

        # Also save as JSON
        output_file = "/workspace/cost_analysis.json"
        with open(output_file, 'w') as f:
            json.dump(results, f, indent=2)
        print(f"✅ Detailed data saved to: {output_file}\n")

    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()
