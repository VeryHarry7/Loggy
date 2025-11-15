# Documentation Cleanup Plan

## Summary
We have 40+ documentation files from iterative development. Most are historical planning docs that are now complete. This plan organizes them for maintainability.

## Actions

### Archive (Move to docs/archive/)
These are complete planning docs - work is done, keep for history:

```bash
# Phase planning docs (all phases complete)
mv docs/PHASE1.1_SETTINGS_DATABASE.md docs/archive/
mv docs/PHASE1.2_SERVICE_MANAGEMENT_UI.md docs/archive/
mv docs/PHASE1.3_SECURITY_HARDENING.md docs/archive/
mv docs/PHASE1.3_1.4_COMPLETION_SUMMARY.md docs/archive/
mv docs/PHASE2_LOG_VISIBILITY_FIX.md docs/archive/
mv docs/PHASE3_TEMPLATE_REFACTORING.md docs/archive/
mv docs/PHASE4.1_TOKEN_ANALYTICS.md docs/archive/
mv docs/PHASE5_REVIEW.md docs/archive/

# Outdated roadmaps (superseded by PROJECT_STATUS.md)
mv docs/RELEASE_ROADMAP.md docs/archive/
mv docs/PRE_LAUNCH_SUMMARY.md docs/archive/
mv docs/RELEASE_TODO.md docs/archive/
mv docs/PENDING_VERIFICATION.md docs/archive/ # or delete after testing

# Old implementation tracking (work complete)
mv docs/IMPLEMENTATION_STATUS.md docs/archive/
mv docs/PROGRESS_UPDATE.md docs/archive/

# Old testing docs (results recorded, tests done)
mv docs/QUICKSTART_TESTING.md docs/archive/
mv docs/QUICK_PATH_A_RESULTS.md docs/archive/
mv docs/PATH_B_RESULTS.md docs/archive/
mv docs/TESTING_COMPLETE.md docs/archive/
mv docs/ARCHITECTURE_VALIDATION.md docs/archive/
mv docs/V1_COMPLETION_SUMMARY.md docs/archive/

# Main project TODO (migrated to PROJECT_STATUS.md)
mv TODO.md docs/archive/
```

### Keep Active (Reference Documentation)
These are actively useful:

- `README.md` - Main documentation
- `PROJECT_STATUS.md` - Current status & roadmap (NEW - this is the source of truth)
- `TRUENAS_DEPLOYMENT.md` - Distribution guide
- `DISTRIBUTION_CHECKLIST.md` - Release process
- `RELEASE_PREP.md` - Quick reference
- `CHANGELOG.md` - Version history
- `docs/AI_FEATURES_DOCUMENTATION.md` - Technical deep-dive
- `docs/REBUILD_WORKFLOW.md` - Developer workflow
- `docs/KNOWN_ISSUES.md` - Issue tracker
- `docs/ROUTE_CHECKLIST.md` - Development standards
- `docs/REFACTORING_SUMMARY.md` - Architecture reference
- `docs/REFACTORING_PROGRESS.md` - Architecture reference

### Keep Historical (Session Records)
These document what was done when:

- `docs/SESSION_*.md` - Session summaries
- `docs/*_COMPLETION_SUMMARY.md` - Not duplicated above
- `docs/test-results.md` - Phase 5 test evidence

### Update README.md
Current README is just a quick command reference. Expand to include:

1. **Project Overview**
   - What is Loggy?
   - Why use it?
   - Key features

2. **Quick Start**
   - TrueNAS deployment
   - Docker deployment
   - Requirements

3. **Features**
   - AI-powered analysis
   - Service management
   - Cost optimization
   - Smart preprocessing

4. **Documentation Links**
   - TrueNAS guide
   - Development guide
   - API documentation

5. **Contributing**
   - How to report issues
   - Development setup
   - Code standards

6. **License**
   - Add LICENSE file

## Execution

```bash
# Run this to clean up:
cd /workspace

# Create archive directory
mkdir -p docs/archive

# Move planning docs
mv docs/PHASE*.md docs/archive/
mv docs/RELEASE_ROADMAP.md docs/archive/
mv docs/PRE_LAUNCH_SUMMARY.md docs/archive/
mv docs/RELEASE_TODO.md docs/archive/
mv docs/IMPLEMENTATION_STATUS.md docs/archive/
mv docs/PROGRESS_UPDATE.md docs/archive/
mv docs/QUICKSTART_TESTING.md docs/archive/
mv docs/QUICK_PATH_A_RESULTS.md docs/archive/
mv docs/PATH_B_RESULTS.md docs/archive/
mv docs/TESTING_COMPLETE.md docs/archive/
mv docs/ARCHITECTURE_VALIDATION.md docs/archive/
mv docs/V1_COMPLETION_SUMMARY.md docs/archive/
mv TODO.md docs/archive/
mv PENDING_VERIFICATION.md docs/archive/

# Create archive README
cat > docs/archive/README.md << 'ARCHIVE_EOF'
# Documentation Archive

This directory contains historical planning and development documents from Loggy's initial development phases. These documents are kept for historical reference but are no longer actively maintained.

## Contents

- **PHASE*.md** - Planning docs for each development phase (all complete)
- **RELEASE_*.md** - Early release planning (superseded by PROJECT_STATUS.md)
- **TODO.md** - Original todo list (migrated to PROJECT_STATUS.md)
- **Testing docs** - Test plans and results from development

## Current Documentation

See the main `/workspace` directory for active documentation:
- `PROJECT_STATUS.md` - Current status and roadmap
- `README.md` - Main project documentation
- `TRUENAS_DEPLOYMENT.md` - Deployment guide

Last archived: 2025-11-15
ARCHIVE_EOF

# Verify what's left
echo "=== Active Documentation ==="
ls -1 *.md 2>/dev/null
echo ""
echo "=== Active docs/ ==="
ls -1 docs/*.md 2>/dev/null | grep -v archive
echo ""
echo "=== Archived ==="
ls -1 docs/archive/*.md 2>/dev/null | wc -l
echo "files archived"
```

## Result

After cleanup:

```
/workspace/
├── README.md                      # Main docs (needs expansion)
├── PROJECT_STATUS.md              # NEW - Source of truth for status/roadmap
├── TRUENAS_DEPLOYMENT.md          # Distribution guide
├── DISTRIBUTION_CHECKLIST.md      # Release process
├── RELEASE_PREP.md                # Quick reference
├── CLEANUP_PLAN.md                # This file
├── CHANGELOG.md                   # Version history
└── docs/
    ├── AI_FEATURES_DOCUMENTATION.md
    ├── REBUILD_WORKFLOW.md
    ├── KNOWN_ISSUES.md
    ├── ROUTE_CHECKLIST.md
    ├── REFACTORING_SUMMARY.md
    ├── REFACTORING_PROGRESS.md
    ├── SESSION_*.md (keep as history)
    ├── test-results.md
    └── archive/
        ├── README.md
        ├── PHASE*.md (14 files)
        ├── TODO.md
        ├── PENDING_VERIFICATION.md
        └── [other archived planning docs]
```

Much cleaner! New contributors can focus on:
1. `PROJECT_STATUS.md` - What's the current state?
2. `README.md` - How do I use/contribute?
3. `docs/` - Technical deep-dives
4. `docs/archive/` - Historical context (if curious)
