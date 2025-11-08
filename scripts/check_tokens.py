#!/usr/bin/env python3
import sqlite3
import json

conn = sqlite3.connect('/workspace/data/conversations.db')
cursor = conn.cursor()

# Check a specific high-token conversation
cursor.execute('''
    SELECT m.id, m.role, m.tokens_used, m.input_tokens, m.output_tokens, m.cost,
           LENGTH(m.content) as content_length, m.log_files_included
    FROM messages m
    WHERE m.conversation_id = 11
    ORDER BY m.id
''')

print('Conversation #11 - Token Breakdown:')
print('=' * 120)
for row in cursor.fetchall():
    try:
        log_count = len(json.loads(row[7])) if row[7] and row[7] != '[]' else 0
    except:
        log_count = 0
    print(f'ID: {row[0]:3d} | Role: {row[1]:9s} | Total: {row[2]:6d} | In: {row[3]:6d} | Out: {row[4]:6d} | ${row[5]:.6f} | Logs: {log_count}')

# Now check what the actual cost breakdown shows
print('\nCost Calculation Check:')
print('=' * 120)
cursor.execute('''
    SELECT id, input_tokens, output_tokens, cost
    FROM messages
    WHERE conversation_id = 11 AND role = 'assistant'
    ORDER BY id
    LIMIT 3
''')

for row in cursor.fetchall():
    msg_id, input_tok, output_tok, actual_cost = row
    # Calculate what cost SHOULD be based on stored tokens
    expected_cost = (input_tok / 1_000_000) * 3.0 + (output_tok / 1_000_000) * 15.0
    print(f'Msg #{msg_id}: Input: {input_tok}, Output: {output_tok}')
    print(f'  Actual cost: ${actual_cost:.6f}')
    print(f'  Expected from (0 input + {output_tok} output @ $15/M): ${expected_cost:.6f}')
    print(f'  Match: {abs(actual_cost - expected_cost) < 0.000001}')
    print()

conn.close()
