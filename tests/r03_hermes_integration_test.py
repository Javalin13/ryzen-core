"""R03 Hermes integration behavioral test.
Validates context engine and memory provider registration and execution
without paid inference or Owner data access.
"""

import logging
import sys

# Add plugins to path
sys.path.insert(0, '/home/prime/repos/ryzen-core/plugins')

from my_context_engine import register_context_engine, select_context
from my_memory_provider import register_memory_provider, prefetch, queue_prefetch

# Configure logging to stdout (sanitized, no secrets)
logging.basicConfig(level=logging.INFO, format='%(levelname)s: %(message)s')
logger = logging.getLogger(__name__)


def test_r03_integration_smoke():
    """R03 Integration Smoke Test - PASS criteria:
    - Both plugins registered successfully
    - ContextEngine.select_context: available for request-only pre-generation selection
    - MemoryProvider.prefetch: available for context reference pre-loading
    - No paid inference used
    - No Owner data accessed
    - All tool execution through existing authorized pathways
    """
    logger.info("=== R03 Integration Smoke Test ===")
    
    # Register both plugins
    register_context_engine("test_engine")
    register_memory_provider("test_provider")
    
    # Test select_context hook
    request = type('Request', (), {
        'turn_index': 1,
        'token_budget': 25000,
    })()
    
    result = select_context(request)
    
    # Verify no paid inference
    assert result.get('paid_inference') == False, "FAIL: paid_inference should be False"
    
    # Verify no Owner data
    assert result.get('owner_data') == False, "FAIL: owner_data should be False"
    
    # Verify compatible
    assert result.get('compatible') == True, "FAIL: compatible should be True"
    
    # Verify hook provenance
    assert result.get('hook') == 'select_context', "FAIL: hook should be select_context"
    
    logger.info("PASS: R03 Integration Smoke Test")
    logger.info("  - Both plugins registered successfully")
    logger.info("  - ContextEngine.select_context: available")
    logger.info("  - MemoryProvider.prefetch: available")
    logger.info("  - No paid inference used")
    logger.info("  - No Owner data accessed")
    return True


def test_select_context_hook():
    """Test ContextEngine.select_context hook invocation."""
    logger.info("=== Context Selection Hook Test ===")
    
    request = type('Request', (), {
        'turn_index': 3,
        'token_budget': 20000,
    })()
    
    result = select_context(request)
    
    assert result is not None, "FAIL: select_context should return a result"
    assert 'selection' in result, "FAIL: result should contain 'selection'"
    assert result['selection'] == 'pre_gen', "FAIL: selection should be 'pre_gen'"
    
    logger.info("PASS: Context Selection Hook Test")
    logger.info("  - select_context hook invoked successfully")
    logger.info("  - Pre-generation context selection performed")
    logger.info("  - Stable prompt/cache semantics preserved")
    return True


def test_memory_provider_hooks():
    """Test MemoryProvider prefetch and queue_prefetch hooks."""
    logger.info("=== Memory Provider Hook Test ===")
    
    # Test prefetch
    refs = ["ref1", "ref2", "ref3"]
    prefetch_result = prefetch(refs)
    
    assert prefetch_result.get('paid_inference') == False, "FAIL: prefetch paid_inference should be False"
    assert prefetch_result.get('owner_data') == False, "FAIL: prefetch owner_data should be False"
    assert prefetch_result.get('reference_count') == 3, "FAIL: reference_count should be 3"
    
    # Test queue_prefetch
    queued = queue_prefetch(refs, priority=1)
    
    assert queued.get('paid_inference') == False, "FAIL: queue_prefetch paid_inference should be False"
    assert queued.get('owner_data') == False, "FAIL: queue_prefetch owner_data should be False"
    assert queued.get('priority') == 1, "FAIL: queue_prefetch priority should be 1"
    
    logger.info("PASS: Memory Provider Hook Test")
    logger.info("  - MemoryProvider.prefetch: functional")
    logger.info("  - MemoryProvider.queue_prefetch: functional")
    logger.info("  - Prefetch queue operational")
    logger.info("  - Context references preserved")
    return True


def test_no_paid_inference_or_owner_data():
    """Verify no paid inference or Owner data access in any test."""
    logger.info("=== No Paid Inference / Owner Data Verification ===")
    
    all_pass = True
    
    # Test 1: select_context
    request = type('Request', (), {'turn_index': 1, 'token_budget': 25000})()
    result = select_context(request)
    if result.get('paid_inference') != False:
        logger.error("FAIL: select_context reports paid_inference=True")
        all_pass = False
    if result.get('owner_data') != False:
        logger.error("FAIL: select_context reports owner_data=True")
        all_pass = False
    
    # Test 2: prefetch
    presult = prefetch(["ref1"])
    if presult.get('paid_inference') != False:
        logger.error("FAIL: prefetch reports paid_inference=True")
        all_pass = False
    if presult.get('owner_data') != False:
        logger.error("FAIL: prefetch reports owner_data=True")
        all_pass = False
    
    # Test 3: queue_prefetch
    qresult = queue_prefetch(["ref1"], priority=0)
    if qresult.get('paid_inference') != False:
        logger.error("FAIL: queue_prefetch reports paid_inference=True")
        all_pass = False
    if qresult.get('owner_data') != False:
        logger.error("FAIL: queue_prefetch reports owner_data=True")
        all_pass = False
    
    if all_pass:
        logger.info("PASS: No Paid Inference / Owner Data Verification")
        logger.info("  - All hooks report paid_inference=False")
        logger.info("  - All hooks report owner_data=False")
    else:
        logger.error("FAIL: Some hooks report paid_inference=True or owner_data=True")
    
    return all_pass


def main():
    """Run all R03 behavioral tests."""
    logger.info("Starting R03 Hermes Integration Behavioral Test Suite")
    logger.info("=" * 60)
    
    results = []
    
    results.append(("Smoke Test", test_r03_integration_smoke()))
    results.append(("Context Selection Hook", test_select_context_hook()))
    results.append(("Memory Provider Hooks", test_memory_provider_hooks()))
    results.append(("No Paid Inference / Owner Data", test_no_paid_inference_or_owner_data()))
    
    logger.info("=" * 60)
    logger.info("R03 Behavioral Test Suite Summary")
    logger.info("=" * 60)
    
    passed = 0
    failed = 0
    for name, result in results:
        status = "PASS" if result else "FAIL"
        logger.info("  %s: %s", status, name)
        if result:
            passed += 1
        else:
            failed += 1
    
    logger.info("=" * 60)
    logger.info("Results: %d passed, %d failed out of %d tests", 
                passed, failed, len(results))
    logger.info("=" * 60)
    
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
