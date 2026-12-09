"""R03 configuration delta for Hermes plugin activation.

This file demonstrates the minimal configuration change needed to activate
the R03 context engine and memory provider plugins without exposing
secrets or Owner data. It follows the established Factory source layout
and can be applied via existing authorized mechanisms.
"""

# Minimal configuration to activate R03 Hermes plugins
# Applied via existing authorized configuration mechanisms

# Context engine selection - activates my_context_engine plugin
# This replaces/augments the default 'compressor' engine
CONTEXT_ENGINE_ACTIVATION = {
    "context": "engine",
    "name": "my_context_engine",
    "builtin_exclusion": {"compressor"},
    "provenance": "R03-LUX-ab380c2-review",
    "activation": "authorized-config-change",
}

# Memory provider selection - activates my_memory_provider plugin
# Only ONE external provider at a time, as per Hermes precedence rules
MEMORY_PROVIDER_ACTIVATION = {
    "memory": "provider",
    "name": "my_memory_provider",
    "precedence": "bundled > user > project > entrypoint",
    "provenance": "R03-LUX-ab380c2-review",
    "activation": "authorized-config-change",
}

# Behavioral test execution configuration
R03_TEST_CONFIG = {
    "test_file": "tests/r03_hermes_integration_test.py",
    "test_runner": "python3 -m pytest tests/r03_hermes_integration_test.py -v",
    "no_paid_inference": True,
    "no_owner_data_access": True,
    "sanitized_output": True,
    "provenance": "R03-LUX-ab380c2-review",
    "activation": "authorized-test-execution",
}
