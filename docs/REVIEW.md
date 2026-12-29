# Review of Loggy 0.9

This is why version 2 is a rebuild instead of a set of patches. Findings marked **reproduced** were confirmed by running the 0.9 code. The rest come from reading it.

## It could no longer answer

- Every Claude model it names has been retired, the last of them on November 30, 2026.
- **Reproduced:** an API key saved in the interface was ignored. Chat always used the key from the environment.

## Its answers could be wrong

- **Reproduced:** Docker's timestamps weren't recognized, so an old line could be stamped with the current time. That likely fed the "hallucinated dates" problem noted in the old docs.
- **Reproduced:** mixing sources with and without a time zone crashed with `can't compare offset-naive and offset-aware datetimes`.
- Files over 100 KB were cut down to lines that looked like errors before Claude saw them, even in "full" mode. The lines that explained an error were often gone.
- Claude got one attempt, on lines chosen in advance by a second model. It couldn't look further.
- Collection skipped stopped containers, so a crashed app was missing exactly when it mattered.
- Several settings, including days back, maximum log size and preprocessing, were saved but never used.

## Security

- **Reproduced:** answers were put on the page without escaping, so text in a log line could run as code in your browser.
- There was no password and no protection against other websites sending requests to Loggy.
- Log lines were stored and sent with passwords and tokens intact.
- The interface loaded scripts from outside servers.

## Reliability and cost

- **Reproduced:** every reply's cost and tokens were counted twice.
- **Reproduced:** the "log files used" list was always empty.
- Waiting for Claude froze the whole app, including its health check.
- All threads shared one database connection.
- Prompt caching was described but never requested.
- The sidebar reloaded every message of every conversation every 10 seconds.
- Database migrations had to be run by hand.
- Collection needed a separate script scheduled on the server.
- The Unraid template pointed to an image and an icon that weren't Loggy's.
- There were no automated tests.

## What replaced it

| Before | Now |
| --- | --- |
| Shell script on a schedule | Built-in collector that reads Docker and files directly |
| A model guesses which files to send | Claude searches the logs itself, over several steps |
| Whole or trimmed files in one prompt | Indexed local database, and only the lines Claude looks up are sent |
| Page waits for the full answer | Answer and search steps appear as they happen |
| Cost shown afterwards, doubled | Correct cost, with a limit per question |
| No tests | Tests and a container start check on every change |

## Decisions to know about

- **No approval step.** 0.9 asked before sending logs. Version 2 uses the source switches, masking and spending limit instead, because Claude now makes several small searches per question.
- **Old aggregated log files aren't imported.** Loggy collects again from Docker and syslog. Old conversations and settings are kept.
- **Claude only.** Local AI, planned in `MULTI_PROVIDER_AI_PLAN.md`, isn't included.

## Not tested yet

- The real Anthropic API. Tests use Anthropic's own library against a stand-in server.
- A real Unraid server.
- A Docker socket proxy.
