#!/bin/sh
# stdio <-> HTTP bridge for macOS/Linux (bridge.ps1 is the Windows twin): the AI app launches this
# script, which forwards each MCP message to the server running inside Anki. When Anki is closed
# it still answers initialize and tools/list (from the cached tool list) so the connector stays usable.
# Runs from the Anki add-on folder or from the Claude extension (which finds the add-on itself).

here=$(cd "$(dirname "$0")" && pwd)
if [ -n "$ANKI_MCP_ADDON_DIR" ]; then
    addon_dir=$ANKI_MCP_ADDON_DIR
elif [ -f "$here/server.py" ]; then
    addon_dir=$here
elif [ "$(uname)" = Darwin ]; then
    addon_dir="$HOME/Library/Application Support/Anki2/addons21/claude_anki_mcp"
else
    addon_dir="${XDG_DATA_HOME:-$HOME/.local/share}/Anki2/addons21/claude_anki_mcp"
fi
user_files="$addon_dir/user_files"
port=$(cat "$addon_dir/meta.json" "$addon_dir/config.json" 2>/dev/null |
    sed -n 's/.*"port"[[:space:]]*:[[:space:]]*\([0-9][0-9]*\).*/\1/p' | head -n 1)
[ -n "$port" ] || port=8767
url="http://127.0.0.1:$port/mcp"

json_string() {
    printf '"%s"' "$(printf '%s' "$1" | sed -e 's/\\/\\\\/g' -e 's/"/\\"/g' | tr '\n\r\t' '   ')"
}

# Crude lookup of a key's string/number value in one JSON-RPC line (only used when Anki is down).
json_value() {
    printf '%s' "$2" | sed -n -E 's/.*"'"$1"'"[[:space:]]*:[[:space:]]*("([^"\\]|\\.)*"|-?[0-9]+)[[:space:]]*[,}].*/\1/p' | head -n 1
}

offline_reply() {
    id=$1 method=$2 line=$3 reason=$4
    case $method in
        initialize)
            version=$(json_value protocolVersion "$line")
            [ -n "$version" ] || version='"2025-06-18"'
            note=$(json_string "Anki is not running right now ($reason). Ask the user to open Anki, then retry.")
            printf '{"jsonrpc":"2.0","id":%s,"result":{"protocolVersion":%s,"capabilities":{"tools":{}},"serverInfo":{"name":"anki-plus","version":"0.1.0"},"instructions":%s}}\n' "$id" "$version" "$note"
            ;;
        ping)
            printf '{"jsonrpc":"2.0","id":%s,"result":{}}\n' "$id"
            ;;
        tools/list)
            tools='[]'
            [ -f "$user_files/tools.json" ] && tools=$(cat "$user_files/tools.json")
            printf '{"jsonrpc":"2.0","id":%s,"result":{"tools":%s}}\n' "$id" "$tools"
            ;;
        tools/call)
            text=$(json_string "Could not reach Anki ($reason). Make sure Anki is open with the 'AI Assistant Connector' add-on installed and enabled.")
            printf '{"jsonrpc":"2.0","id":%s,"result":{"content":[{"type":"text","text":%s}],"isError":true}}\n' "$id" "$text"
            ;;
        *)
            printf '{"jsonrpc":"2.0","id":%s,"error":{"code":-32603,"message":%s}}\n' "$id" "$(json_string "Anki unreachable: $reason")"
            ;;
    esac
}

while IFS= read -r line || [ -n "$line" ]; do
    case $line in *[![:space:]]*) ;; *) continue ;; esac
    token=$(tr -d '[:space:]' 2>/dev/null < "$user_files/token.txt")
    reply=$(printf '%s' "$line" | curl -sS --noproxy '*' --max-time 330 -X POST \
        -H 'Content-Type: application/json' -H 'Accept: application/json, text/event-stream' \
        -H "Authorization: Bearer $token" --data-binary @- -w '\n%{http_code}' "$url" 2>/dev/null)
    status=$?
    code=$(printf '%s' "$reply" | tail -n 1)
    if [ $status -eq 0 ] && [ "$code" = 200 ]; then
        printf '%s\n' "$reply" | sed '$d'
        continue
    fi
    [ $status -eq 0 ] && [ "$code" = 202 ] && continue
    if [ $status -ne 0 ]; then
        reason="cannot connect to 127.0.0.1:$port"
    elif [ "$code" = 401 ]; then
        reason="token rejected; restart Anki"
    else
        reason="HTTP $code"
    fi
    id=$(json_value id "$line")
    method=$(json_value method "$line" | tr -d '"')
    [ -n "$id" ] && [ -n "$method" ] && offline_reply "$id" "$method" "$line" "$reason"
done
