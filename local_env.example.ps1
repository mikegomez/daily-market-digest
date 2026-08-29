# Copy this file to local_env.ps1 (already gitignored, won't be committed)
# and fill in your real values. Then run:
#   . .\local_env.ps1
#   python daily_digest.py

$env:RESEND_API_KEY = "re_your_key_here"
$env:DIGEST_FROM_EMAIL = "onboarding@resend.dev"
$env:DIGEST_TO_EMAIL = "you@example.com"
$env:ANTHROPIC_API_KEY = ""   # optional, leave blank to skip the "why" step
