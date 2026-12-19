#!/bin/sh
# Git pre-commit hook: block the commit if gitleaks finds a secret in staged changes.
# Install once per clone:  cp scripts/pre-commit-gitleaks.sh .git/hooks/pre-commit
# Needs gitleaks on PATH (Windows: winget install --id Gitleaks.Gitleaks).
GITLEAKS=$(command -v gitleaks || command -v gitleaks.exe)
if [ -z "$GITLEAKS" ]; then
    # winget installs here; PATH only updates after a new terminal.
    GITLEAKS=$(ls "$LOCALAPPDATA"/Microsoft/WinGet/Packages/Gitleaks.Gitleaks_*/gitleaks.exe 2>/dev/null | head -n 1)
fi
if [ -z "$GITLEAKS" ]; then
    echo "pre-commit: gitleaks not found - install it, or the commit is blocked (fail closed)."
    exit 1
fi
"$GITLEAKS" git --pre-commit --staged --redact --no-banner -v || {
    echo "pre-commit: possible secret found (shown redacted above). Commit blocked."
    exit 1
}
