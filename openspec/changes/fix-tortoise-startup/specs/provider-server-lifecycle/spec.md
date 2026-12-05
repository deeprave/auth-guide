# Spec Delta

## MODIFIED Requirements

### Requirement: Provider service lifecycle
The provider CLI SHALL start the configured local provider as a background
service, stop it, report its status, restart it, and offer a foreground mode
for development or external supervision. Background startup SHALL use a
detached self-executing child rather than directly forking an active async
runtime. A successful start SHALL make the existing HTTPS management API
available using the configured TLS authority and account store, including
bearer authentication with credentials issued during explicit provider setup.

#### Scenario: Provider starts in the background
- **WHEN** an operator starts a configured provider without foreground mode
- **THEN** the CLI returns after the provider is ready and the HTTPS management
  API accepts trusted connections

#### Scenario: Provider runs in the foreground
- **WHEN** an operator requests foreground mode
- **THEN** the provider remains attached to the operator terminal until stopped

#### Scenario: A bootstrapped administrator authenticates after startup
- **WHEN** a provider starts after explicit setup and receives its initial
  administrator bearer over trusted HTTPS
- **THEN** its management API authenticates that bearer successfully
