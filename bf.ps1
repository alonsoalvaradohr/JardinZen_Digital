param([Parameter(ValueFromRemainingArguments=$true)][string[]]$ArgsRest)
& python "$PSScriptRoot\brujula_factory.py" @ArgsRest
exit $LASTEXITCODE
