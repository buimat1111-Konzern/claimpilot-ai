@echo off
rem Starts the local n8n for the ClaimPilot intake extension.
rem   - listens on 127.0.0.1 only (n8n's default would be every network interface)
rem   - sends no usage statistics (diagnostics off)
rem n8n keeps its own data (SQLite database, encryption key, owner account) in %USERPROFILE%\.n8n,
rem outside this repository. Stop it with Ctrl+C.
setlocal
set N8N_LISTEN_ADDRESS=127.0.0.1
set N8N_DIAGNOSTICS_ENABLED=false
call n8n.cmd start
