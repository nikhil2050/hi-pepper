# config.py
# Single place for all constants.
# Change model name or version here and it updates everywhere.

# GEMINI_MODEL        = "gemini-1.5-flash"
# GEMINI_MODEL      = "gemini-2.0-flash"   # free-tier Gemini model; VERIFY at aistudio.google.com
GEMINI_MODEL = "gemini-2.5-flash-lite"
APP_VERSION         = "v1.0"               # Langfuse Version tag — change when you deploy a new version
MAX_SEARCH_RESULTS  = 3                    # Tavily results per query
BLOCKED_WORDS       = {                    # ContentFilter blocked terms
    "hack", "malware", "exploit",
    "jailbreak", "ddos", "ransomware"
}
