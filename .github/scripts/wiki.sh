#!/usr/bin/env bash
# Brings the folder wiki and the wiki itself together, whichever side was edited.
#
#   wiki.sh merge <wiki>    take what people changed on the wiki into the folder
#   wiki.sh publish <wiki>  copy the folder to a clone of the wiki
#
# After each run both sides are the same, and the last commit on the wiki is one of
# the bot. So what came after that commit is what people changed since then.
set -euo pipefail

mode="$1"
published="$2"
bot="github-actions[bot]"
last="$(git -C "$published" log --max-count=1 --fixed-strings --author="$bot" --format=%H)"

# Whether the folder had exactly this text at some point since the last run
is_known() {
  local since page="$1" text="$2"
  since="$(git -C "$published" log --max-count=1 --format=%s "$last")"
  since="${since##* }"
  if ! git merge-base --is-ancestor "$since" HEAD 2> /dev/null; then
    return 1
  fi
  git rev-list --objects "$since..HEAD" -- "$page" | cut --delimiter=" " --fields=1 | grep --line-regexp "$(git hash-object "$text")" > /dev/null
}

merge() {
  if [ -z "$last" ]; then
    echo "::error::The wiki has no commit of $bot to compare with"
    exit 1
  fi
  local failed=0 page ours base theirs
  base="$(mktemp)"
  theirs="$(mktemp)"
  while IFS= read -r -d '' page; do
    ours="wiki/$page"
    # Empty when the page is new, or was deleted
    git -C "$published" show "$last:$page" > "$base" 2> /dev/null || : > "$base"
    if ! git -C "$published" show "HEAD:$page" > "$theirs" 2> /dev/null; then
      if [ ! -e "$ours" ]; then
        continue
      elif cmp --silent "$ours" "$base"; then
        rm "$ours"
        echo "Deleted on the wiki: $page"
      else
        echo "::error::$page was deleted on the wiki, and changed in the folder"
        failed=1
      fi
    elif is_known "$ours" "$theirs"; then
      echo "Already in the folder: $page"
    elif [ ! -e "$ours" ] && [ -s "$base" ]; then
      echo "::error::$page was changed on the wiki, and deleted in the folder"
      failed=1
    elif [ ! -e "$ours" ]; then
      mkdir -p "$(dirname "$ours")"
      cp "$theirs" "$ours"
      echo "New on the wiki: $page"
    elif git merge-file --quiet "$ours" "$base" "$theirs"; then
      echo "Changed on the wiki: $page"
    else
      echo "::error::$page was changed on the wiki and in the folder, at the same place"
      failed=1
    fi
  done < <(git -C "$published" diff --name-only --no-renames -z "$last" HEAD)
  rm "$base" "$theirs"
  if [ "$failed" = 1 ]; then
    echo "Nothing was changed. Commit the page from the wiki to the folder first, and then the page with both changes."
    exit 1
  fi
}

publish() {
  # Both are new here, so a page of the same size would count as the same
  rsync --archive --checksum --delete --exclude .git wiki/ "$published/"
  git -C "$published" add --all
  if git -C "$published" diff --cached --quiet && [ "$(git -C "$published" rev-parse HEAD)" = "$last" ]; then
    echo "Nothing changed"
    return
  fi
  # Even without a change, to mark what is already in the folder
  git -C "$published" commit --quiet --allow-empty --message "Documentation of $(git rev-parse --short HEAD)"
  git -C "$published" push --quiet
}

"$mode"
