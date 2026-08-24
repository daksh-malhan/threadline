#!/usr/bin/env bash
# Full-history privacy and secret audit for this repository.
#
#   ./ops/audit-privacy.sh
#
# Walks every blob reachable from every ref, plus every commit message, looking
# for credentials, personal identifiers and account-linkable Instagram/Discord
# ids. Then proves .gitignore actually blocks the files that must never be
# committed. Exits non-zero on any finding. Run it before every push.
#
# Machine-specific strings — your handle, your ids, a shortcode you once pasted
# into a doc — do not belong in a public script, because writing them here
# publishes them. Put them one-regex-per-line in:
#
#     ops/audit-private-patterns.txt      (gitignored, optional)
#
# and this script will scan for those too.

cd "$(git rev-parse --show-toplevel)" || exit 2
FAIL=0
hit () { echo "  ❌ $1"; FAIL=1; }
ok  () { echo "  ✅ $1"; }

ALL_BLOBS=$(mktemp); ALL_MSGS=$(mktemp)
trap 'rm -f "$ALL_BLOBS" "$ALL_MSGS"' EXIT

git rev-list --objects --all \
  | git cat-file --batch-check='%(objecttype) %(objectname) %(rest)' \
  | awk '$1=="blob" {print $2" "$3}' > "$ALL_BLOBS"
# Bodies only. Authorship is checked separately, in step 8.
git log --all --format='%B' > "$ALL_MSGS"

scan_history () {  # $1 = label, $2 = extended regex
  local found msg
  found=$(
    while read -r sha path; do
      # Skip the lockfile (thousands of hashes, holds none of these secrets)
      # and this script, whose own pattern list would otherwise match itself.
      # bash 3.2 mis-parses `case` inside a command substitution, hence `if`.
      if [ "$path" = "uv.lock" ] || [ "$path" = "ops/audit-privacy.sh" ]; then continue; fi
      if git cat-file -p "$sha" 2>/dev/null | grep -aoiE "$2" | head -1 | grep -q .; then
        echo "$path"
      fi
    done < "$ALL_BLOBS" | sort -u
  )
  msg=$(grep -aoiE "$2" "$ALL_MSGS" | sort -u | head -3)
  if [ -n "$found" ] || [ -n "$msg" ]; then
    hit "$1"
    [ -n "$found" ] && echo "$found" | sed 's/^/       blob: /' | head -5
    [ -n "$msg" ]   && echo "$msg"   | sed 's/^/       msg:  /'
  else
    ok "$1"
  fi
}

echo "── 1. Machine and account identifiers, across all $(git rev-list --all --count) commits ──"
scan_history "absolute home paths"    '/Users/[a-z][a-z0-9._-]+|/home/[a-z][a-z0-9._-]+'
scan_history "email addresses"        '[A-Za-z0-9._%+-]+@(gmail|outlook|hotmail|yahoo|icloud|proton(mail)?)\.[a-z]{2,}'
scan_history "AI session links"       'claude\.ai/code/session|chatgpt\.com/c/'

echo
echo "── 2. Credentials and tokens ──"
scan_history "Discord bot token"      '[MNO][A-Za-z0-9_-]{23,26}\.[A-Za-z0-9_-]{6}\.[A-Za-z0-9_-]{27,40}'
scan_history "Discord webhook URL"    'discord(app)?\.com/api/webhooks/[0-9]+'
scan_history "GitHub token"           'gh[pousr]_[A-Za-z0-9]{30,}'
scan_history "Slack / Stripe / AWS"   'xox[baprs]-[0-9A-Za-z-]{10,}|sk_(live|test)_[0-9A-Za-z]{20,}|AKIA[0-9A-Z]{16}'
scan_history "model provider key"     'sk-(ant-)?[A-Za-z0-9_-]{20,}'
scan_history "private key block"      'BEGIN (RSA |EC |OPENSSH |PGP )?PRIVATE KEY'
scan_history "Instagram session data" 'sessionid=|csrftoken=|ds_user_id=|IGT:[0-9]'
scan_history "password assignment"    '(IG_)?PASSWORD[[:space:]]*[=:][[:space:]]*["'"'"'][^"'"'"']+'
scan_history "bearer / basic auth"    'authorization["'"'"']?[[:space:]]*[=:][[:space:]]*["'"'"']?(Bearer|Basic) [A-Za-z0-9]'

echo
echo "── 3. Account-linkable Instagram / Discord ids ──"
# Real ids leak who you talk to. Fabricate them in tests and redact them in docs.
scan_history "real thread/message markers" 'ig[tm]:[0-9]{15,}'
scan_history "Instagram media id pair"     '[0-9]{17,20}_[0-9]{8,12}'
scan_history "snowflake in a marker"       'ig[tm]:[0-9]{17,19}@'

PRIV=ops/audit-private-patterns.txt
if [ -f "$PRIV" ]; then
  echo
  echo "── 3b. Local private patterns ($PRIV) ──"
  n=0
  while IFS= read -r pat; do
    case "$pat" in ''|\#*) continue;; esac
    n=$((n+1)); scan_history "private pattern #$n" "$pat"
  done < "$PRIV"
  [ "$n" -eq 0 ] && ok "file present but empty"
fi

echo
echo "── 4. Files that must never exist in any commit ──"
BAD=$(git log --all --diff-filter=A --name-only --format='' \
      | sort -u \
      | grep -iE '(^|/)\.env$|session\.json|\.sqlite3|(^|/)logs/|media_cache/|graphify-out/|(^|/)\.claude/|\.pem$|\.key$|id_rsa' || true)
if [ -n "$BAD" ]; then
  hit "forbidden paths present in history"; echo "$BAD" | sed 's/^/       /'
else
  ok "no .env / session.json / database / logs / media / graph / .claude ever committed"
fi

echo
echo "── 5. .gitignore actually blocks them (live check) ──"
for f in .env session.json igdc.sqlite3 igdc.sqlite3-wal logs/x.log media_cache/x.jpg \
         graphify-out/graph.json .claude/RESUME.md ops/audit-private-patterns.txt .DS_Store; do
  if git check-ignore -q "$f"; then ok "ignored: $f"; else hit "NOT ignored: $f"; fi
done
if git check-ignore -q .env.example; then
  hit ".env.example is ignored, but it must be committed"
else
  ok ".env.example is committable"
fi

echo
echo "── 6. .env.example holds no real values ──"
POPULATED=$(sed 's/#.*//; s/[[:space:]]*$//' .env.example \
  | grep -E '^(DISCORD_TOKEN|DISCORD_GUILD_ID|INBOX_CHANNEL_ID|CONTROL_CHANNEL_ID|OWNER_USER_ID|IG_USERNAME)=.+' || true)
if [ -n "$POPULATED" ]; then
  hit ".env.example has a populated credential field"; echo "$POPULATED" | sed 's/^/       /'
else
  ok "every credential field in .env.example is empty"
fi

echo
echo "── 7. Working tree ──"
if [ -n "$(git status --porcelain)" ]; then
  hit "working tree dirty — audit the committed state, not a half-staged one"
  git status --short | sed 's/^/       /'
else
  ok "clean"
fi
UNTRACKED=$(git status --porcelain --untracked-files=all | grep '^??' || true)
if [ -n "$UNTRACKED" ]; then
  hit "unignored files loose in the tree — a git add -A would sweep these in"
  echo "$UNTRACKED" | sed 's/^/       /'
else
  ok "nothing unignored is loose in the tree"
fi

echo
echo "── 8. Commit authorship ──"
git log --all --format='%an <%ae>%n%cn <%ce>' | sort -u | sed 's/^/       /'
if git log --all --format='%ae %ce' | grep -qiE '@(gmail|outlook|hotmail|yahoo|icloud|proton(mail)?)\.'; then
  hit "a personal email is still in commit metadata"
else
  ok "no personal email in any author or committer field"
fi

echo
echo "── 9. High-entropy strings across full history (excl. uv.lock) ──"
ENT=$(while read -r sha path; do
  if [ "${path##*/}" = "uv.lock" ]; then continue; fi
  git cat-file -p "$sha" 2>/dev/null \
    | grep -aoE '[A-Za-z0-9+/_-]{40,}={0,2}' \
    | grep -avE '^[0-9]+$|^[a-f0-9]+$|^[A-Za-z_.-]+$' \
    | grep -av '/' \
    | sed "s|^|$path: |"
done < "$ALL_BLOBS" | sort -u)
if [ -n "$ENT" ]; then
  hit "candidate high-entropy strings — review each by hand"; echo "$ENT" | head -20 | sed 's/^/       /'
else
  ok "no unexplained high-entropy strings"
fi

echo
if [ $FAIL -eq 0 ]; then echo "════ AUDIT PASSED ════"; else echo "════ AUDIT FAILED ════"; fi
exit $FAIL
