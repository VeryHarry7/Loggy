#!/usr/bin/env python3
"""
Cost analysis script for Loggy application.
Queries the SQLite database to extract real usage metrics.
"""
import sqlite3
import json
from datetime import datetime
from pathlib import Path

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
