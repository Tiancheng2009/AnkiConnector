# stdio <-> HTTP bridge: the AI app launches this script, which forwards each MCP message
# to the server running inside Anki. When Anki is closed it still answers initialize
# and tools/list (from the cached tool list) so the connector stays usable.
# Runs from the Anki add-on folder or from the Claude extension (which finds the add-on itself).

$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$addonDir = if ($env:ANKI_MCP_ADDON_DIR) { $env:ANKI_MCP_ADDON_DIR }
            elseif (Test-Path (Join-Path $here 'server.py')) { $here }
            else { Join-Path $env:APPDATA 'Anki2\addons21\claude_anki_mcp' }
$userFiles = Join-Path $addonDir 'user_files'
$port = 8767
try {
    $saved = (Get-Content (Join-Path $addonDir 'meta.json') -Raw | ConvertFrom-Json).config.port
    $port = if ($saved) { [int]$saved } else { [int]((Get-Content (Join-Path $addonDir 'config.json') -Raw | ConvertFrom-Json).port) }
} catch {}
$url = "http://127.0.0.1:$port/mcp"

$utf8 = New-Object System.Text.UTF8Encoding $false
$stdin = New-Object System.IO.StreamReader([Console]::OpenStandardInput(), $utf8)
$stdout = New-Object System.IO.StreamWriter([Console]::OpenStandardOutput(), $utf8)
$stdout.AutoFlush = $true

function Get-Token {
    $path = Join-Path $userFiles 'token.txt'
    if (Test-Path $path) { return (Get-Content $path -Raw).Trim() }
    return ''
}

function Send-ToAnki([string]$body) {
    $req = [System.Net.HttpWebRequest]::Create($url)
    $req.Method = 'POST'
    $req.Proxy = $null
    $req.ContentType = 'application/json'
    $req.Accept = 'application/json, text/event-stream'
    $req.Timeout = 330000
    $req.ReadWriteTimeout = 330000
    $req.Headers.Add('Authorization', "Bearer $(Get-Token)")
    $bytes = $utf8.GetBytes($body)
    $req.ContentLength = $bytes.Length
    $stream = $req.GetRequestStream()
    $stream.Write($bytes, 0, $bytes.Length)
    $stream.Close()
    $resp = $req.GetResponse()
    try {
        $reader = New-Object System.IO.StreamReader($resp.GetResponseStream(), $utf8)
        return $reader.ReadToEnd()
    } finally { $resp.Close() }
}

function ConvertTo-JsonString([string]$s) {
    return '"' + ($s -replace '\\', '\\' -replace '"', '\"' -replace "`r", '\r' -replace "`n", '\n') + '"'
}

function Get-OfflineReply($msg, [string]$reason) {
    $id = if ($msg.id -is [string]) { ConvertTo-JsonString $msg.id } else { [string]$msg.id }
    switch ($msg.method) {
        'initialize' {
            $ver = if ($msg.params.protocolVersion) { $msg.params.protocolVersion } else { '2025-06-18' }
            $note = ConvertTo-JsonString "Anki is not running right now ($reason). Ask the user to open Anki, then retry."
            return "{`"jsonrpc`":`"2.0`",`"id`":$id,`"result`":{`"protocolVersion`":$(ConvertTo-JsonString $ver),`"capabilities`":{`"tools`":{}},`"serverInfo`":{`"name`":`"anki-plus`",`"version`":`"0.2.1`"},`"instructions`":$note}}"
        }
        'ping' { return "{`"jsonrpc`":`"2.0`",`"id`":$id,`"result`":{}}" }
        'tools/list' {
            $cache = Join-Path $userFiles 'tools.json'
            $list = if (Test-Path $cache) { [System.IO.File]::ReadAllText($cache, $utf8) } else { '[]' }
            return "{`"jsonrpc`":`"2.0`",`"id`":$id,`"result`":{`"tools`":$list}}"
        }
        'tools/call' {
            $text = ConvertTo-JsonString "Could not reach Anki ($reason). Make sure Anki is open with the 'AI Assistant Connector' add-on installed and enabled."
            return "{`"jsonrpc`":`"2.0`",`"id`":$id,`"result`":{`"content`":[{`"type`":`"text`",`"text`":$text}],`"isError`":true}}"
        }
        default {
            return "{`"jsonrpc`":`"2.0`",`"id`":$id,`"error`":{`"code`":-32603,`"message`":$(ConvertTo-JsonString "Anki unreachable: $reason")}}"
        }
    }
}

while ($null -ne ($line = $stdin.ReadLine())) {
    if (-not $line.Trim()) { continue }
    try {
        $reply = Send-ToAnki $line
        if ($reply) { $stdout.WriteLine($reply) }
    } catch {
        $err = $_.Exception
        while ($err.InnerException) { $err = $err.InnerException }
        $reason = $err.Message
        if ($_.Exception.InnerException -is [System.Net.WebException] -and $_.Exception.InnerException.Response) {
            $code = [int]$_.Exception.InnerException.Response.StatusCode
            $reason = if ($code -eq 401) { 'token rejected; restart Anki' } else { "HTTP $code" }
        }
        try { $msg = $line | ConvertFrom-Json } catch { continue }
        if ($null -ne $msg.id -and $msg.method) { $stdout.WriteLine((Get-OfflineReply $msg $reason)) }
    }
}
