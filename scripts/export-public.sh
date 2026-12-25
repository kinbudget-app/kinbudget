#!/usr/bin/env bash
# Copies this repository into a new folder as a fresh git repository with no history, ready to
# publish. Files git ignores are never copied, and neither is anything listed in EXCLUDE.
#
# Before it finishes, every file is searched for the whole words in deploy/private-words.txt (one per
# line, ignored by git): host names, addresses, names. Any match stops the export.
#
#   scripts/export-public.sh ../kinbudget-public
set -euo pipefail
cd "$(dirname "$0")/.."
target=${1:?Give the folder to create, for example ../kinbudget-public}
words=deploy/private-words.txt

# Internal notes that describe one household and its mailbox.
EXCLUDE=(docs/plan.md)

[[ -e "$target" ]] && { echo "$target already exists. Choose a new folder." >&2; exit 1; }
[[ -s "$words" ]] || { echo "Add the words to look for to $words first." >&2; exit 1; }

mkdir -p "$target"
{ git ls-files; git ls-files --others --exclude-standard; } | sort -u | while read -r file; do
  [[ -f "$file" ]] || continue # deleted but not yet committed
  for skip in "${EXCLUDE[@]}"; do [[ "$file" == "$skip" ]] && continue 2; done
  mkdir -p "$target/$(dirname "$file")"
  cp -p "$file" "$target/$file"
done

if found=$(grep -rniIw -F -f "$words" "$target"); then
  echo "$found" | cut -c1-200 >&2
  echo "Private words found. Nothing is published: fix them, delete $target and run again." >&2
  exit 1
fi

git -C "$target" init -q -b main
git -C "$target" add -A
echo "Ready in $target: $(git -C "$target" ls-files | wc -l) files, staged and not yet committed."
