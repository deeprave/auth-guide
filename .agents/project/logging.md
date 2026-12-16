# Logging

The current implementation supports configurable console, file and syslog output and log levels. HTTP access targets receive structural redaction; ordered substitution rules can be configured through `redactor_file`. Configured substitutions bypass TRACE. Secrets must not appear in logs. No retention policy or additional PII rule is established.
