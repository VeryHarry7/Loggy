# Git Commit Reminder for Claude Code Sessions

**IMPORTANT:** Commit changes to git regularly during work sessions to prevent data loss.

## When to Commit

### ✅ **Commit After:**
1. **Completing a phase or major feature** (e.g., Phase 1.3, Phase 1.4)
2. **Significant refactoring** (e.g., template components, error handling)
3. **Bug fixes** (especially security-related ones)
4. **Every 30-60 minutes of active development** (checkpoint commits)
5. **Before attempting risky changes** (easy rollback)
6. **When switching tasks** (clear state boundary)

### ⚠️ **Don't Commit:**
- Broken/non-functional code (unless WIP branch)
- Sensitive data (.env files, API keys)
- Generated files already in .gitignore
- Half-finished work without clear TODO comments

---

## Quick Commit Workflow

```bash
# 1. Check status
git status

# 2. Stage all changes (or specific files)
git add .
# OR: git add path/to/specific/file

# 3. Commit with descriptive message
git commit -m "Brief summary

Detailed description:
- What changed
- Why it changed
- Any breaking changes

🤖 Generated with [Claude Code](https://claude.com/claude-code)

Co-Authored-By: Claude <noreply@anthropic.com>"

# 4. Verify commit
git log -1 --stat
```

---

## Commit Message Format

### **Good Examples:**

```
Phase 1.3: Add User Context Field

- Added Context tab to Settings UI
- Persists to settings database
- Character counter with live updates
```

```
Fix: Resolve tab flashing on page refresh

- Changed tab initialization to immediate execution
- Prevents FOUC by starting all tabs hidden
- Tested across all 4 tabs
```

```
Refactor: Extract service management to dedicated service

- Created ServicesService class
- Moved CRUD operations from routes
- Added comprehensive docstrings
```

### **Bad Examples:**

```
stuff
```

```
fixed things
```

```
updates
```

---

## Checkpoint Commits (Long Sessions)

During long work sessions, create checkpoint commits every 30-60 minutes:

```bash
git add .
git commit -m "WIP: Phase 1.3 - Context tab UI in progress

Current state:
- Context tab HTML complete
- Backend routes TODO
- Testing TODO

Checkpoint at $(date)"
```

This allows easy rollback if something breaks.

---

## Session End Checklist

Before ending a session, always:

1. ✅ Check `git status` for uncommitted changes
2. ✅ Stage and commit all working code
3. ✅ Verify commit with `git log -1`
4. ✅ Push to remote if applicable (`git push`)
5. ✅ Document incomplete work in commit or TODO comments

---

## Recovery from Lost Session

If a session is lost without commits:

1. Check `git status` to see what survived
2. Review changed files with `git diff`
3. Salvage what's usable
4. May need to redo work if uncommitted

**Prevention is better than recovery** - commit regularly!

---

## Automation Ideas (Future)

Consider adding:
- Git hook to remind about commits after X minutes
- Alias: `git quick-save` = `git add . && git commit -m "WIP: Checkpoint"`
- CI/CD that validates commit messages

---

**Remember:** Commits are cheap, data loss is expensive. When in doubt, commit!

**Last Updated:** November 6, 2025
