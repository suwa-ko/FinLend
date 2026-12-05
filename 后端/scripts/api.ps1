# ============================================================================
# Small helper for calling this API from Windows PowerShell 5.1.
#
# It fixes two well-known 5.1 problems:
#   1. Chinese in JSON responses shows as garbage, because the server sends
#      UTF-8 but 5.1 decodes the body with the system codepage (GBK).
#   2. Errors do not print the HTTP status code (401 / 403 / 422 ...).
#
# NOTE: keep this file ASCII-only. PowerShell 5.1 reads .ps1 files with the
# system codepage (GBK on Chinese Windows) unless the file carries a UTF-8
# BOM, so Chinese comments here would break the parser.
#
# Usage (load once per terminal window, from the project folder):
#
#     . .\scripts\api.ps1
#
#     Api "/health"
#     $login = Api "/api/auth/login" -Method POST -Json '{"username":"alice","password":"123456"}'
#     $h = @{ Authorization = "Bearer $($login.access_token)" }
#     Api "/api/auth/me" -Headers $h
#
# The leading dot + space means "import the function into this session".
# ============================================================================

function Api {
    param(
        [Parameter(Mandatory = $true)][string]$Path,
        [string]$Method = 'GET',
        [string]$Json,
        [hashtable]$Headers
    )

    $params = @{
        Uri             = "http://127.0.0.1:8000$Path"
        Method          = $Method
        UseBasicParsing = $true
    }
    if ($Headers) { $params.Headers = $Headers }
    if ($Json) {
        # Send the body as UTF-8 bytes, otherwise Chinese arrives as "?".
        $params.Body = [System.Text.Encoding]::UTF8.GetBytes($Json)
        $params.ContentType = 'application/json; charset=utf-8'
    }

    try {
        $resp = Invoke-WebRequest @params

        # Decode the body as UTF-8 by hand, otherwise Chinese turns into garbage.
        if ($null -ne $resp.RawContentStream) {
            $text = [System.Text.Encoding]::UTF8.GetString($resp.RawContentStream.ToArray())
        }
        else {
            $text = $resp.Content
        }
        return ($text | ConvertFrom-Json)
    }
    catch {
        $response = $_.Exception.Response
        if ($null -ne $response) {
            $status = [int]$response.StatusCode

            # Decode the error body as UTF-8 too.
            $body = ''
            try {
                $stream = $response.GetResponseStream()
                $reader = New-Object System.IO.StreamReader($stream, [System.Text.Encoding]::UTF8)
                $body = $reader.ReadToEnd()
            }
            catch {
                $body = "$($response.Content)"
            }

            Write-Host "HTTP $status  $body" -ForegroundColor Red
        }
        else {
            Write-Host $_.Exception.Message -ForegroundColor Red
        }
    }
}
