#!/usr/bin/env bash
# Replica side of the Brain sync. One Owner per file: pull *-claude-* files, push *-hermes-* files.
# DRY=1 only shows what would change. A run that would delete more than MAXDEL files changes nothing.
set -uo pipefail
# Log every line of output with a timestamp. The caller still sees the output.
exec > >(while IFS= read -r l; do printf '%s %s\n' "$(date -Is)" "$l"; done | tee -a "$HOME/.hermes/logs/brain-sync.log") 2>&1
echo "start${DRY:+ (dry run)}"
MASTER="${BRAIN_MASTER:-user@laptop}"; PORT=2222; KEY="$HOME/.ssh/brain_ed25519"; MAXDEL=20
BRAIN="$HOME/brain"
SSH="ssh -i $KEY -p $PORT -o BatchMode=yes -o IdentitiesOnly=yes -o ConnectTimeout=8"

mkdir -p "$BRAIN/notes" "$BRAIN/sessions" "$BRAIN/inbox"
# Warn about files the sync skips: a name with no Owner (YYYY-MM-DD-claude|hermes-...) stays on this machine only.
(cd "$BRAIN" && find notes sessions -maxdepth 1 -type f -regextype posix-extended ! -regex '.*/[0-9]{4}-[0-9]{2}-[0-9]{2}-(claude|hermes)-.*\.md' | sed 's/^/WARN not synced, name has no Owner: /')
exec 9>"$BRAIN/.sync.lock"
flock -n 9 || { echo "sync already running"; exit 0; }

$SSH "$MASTER" true 2>/dev/null || { echo "master offline, skipping"; exit 0; }
# Guard: a missing master Brain must never turn into a delete on this side.
$SSH "$MASTER" 'test -f ~/brain/AGENTS.md' || { echo "ABORT: master ~/brain/AGENTS.md missing"; exit 1; }

# pass <extra rsync flags>: pull master-owned files, push replica-owned files, per folder
pass() {
  rsync -rt --itemize-changes "$@" -e "$SSH" "$MASTER:brain/AGENTS.md" "$BRAIN/AGENTS.md" || return 1
  for d in notes sessions; do
    rsync -rt --itemize-changes --delete "$@" --include='????-??-??-claude-*.md' --exclude='*' \
      -e "$SSH" "$MASTER:brain/$d/" "$BRAIN/$d/" || return 1
    rsync -rt --itemize-changes --delete "$@" --include='????-??-??-hermes-*.md' --exclude='*' \
      -e "$SSH" "$BRAIN/$d/" "$MASTER:brain/$d/" || return 1
  done
}

plan=$(pass --dry-run) || { echo "sync FAILED in preview"; exit 1; }
n=$(grep -c '^\*deleting' <<<"$plan")
if [ "$n" -gt "$MAXDEL" ]; then echo "ABORT: $n deletes planned (limit $MAXDEL), nothing changed"; exit 1; fi
if [ -n "${DRY:-}" ]; then echo "$plan"; echo "dry run: $n delete(s) planned"; exit 0; fi
pass >/dev/null && echo "sync ok $(date -Is) ($n deleted)" || { echo "sync FAILED"; exit 1; }
