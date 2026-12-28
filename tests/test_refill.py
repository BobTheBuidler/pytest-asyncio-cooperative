"""Queued tests can use each free slot after a completed batch."""

import sys

import pytest


@pytest.mark.parametrize("outcome", ["pass", "fail", "cancel"])
def test_refills_free_slots_after_batch(pytester, outcome):
    pytester.makeini(
        """
        [pytest]
        max_asyncio_tasks = 3
        asyncio_task_timeout = 2
    """
    )
    pytester.makeconftest(
        """
        import asyncio

        original_wait = asyncio.wait
        sizes = []

        async def record_wait(tasks, **kwargs):
            sizes.append(len(tasks))
            return await original_wait(tasks, **kwargs)

        def pytest_sessionstart(session):
            asyncio.wait = record_wait

        def pytest_sessionfinish(session):
            asyncio.wait = original_wait
    """
    )
    pytester.makepyfile(
        """
        import asyncio
        import pytest

        from conftest import sizes

        finished = set()
        active = set()
        ready = asyncio.Event()

        @pytest.mark.parametrize("case", range(6))
        @pytest.mark.asyncio_cooperative
        async def test_batch(case):
            if case < 3:
                try:
                    FIRST_OUTCOME
                finally:
                    await asyncio.sleep(0)
                    finished.add(case)
                return

            assert finished == {0, 1, 2}
            assert min(sizes) == 3
            active.add(case)
            try:
                assert len(active) <= 3
                if active == {3, 4, 5}:
                    ready.set()
                # All three must start before any of them can finish.
                await asyncio.wait_for(ready.wait(), timeout=1)
            finally:
                active.remove(case)
        """.replace(
            "FIRST_OUTCOME",
            {
                "pass": "pass",
                "fail": "raise ValueError('first batch failure')",
                "cancel": "await asyncio.Event().wait()",
            }[outcome],
        )
    )
    result = pytester.runpytest()
    result.assert_outcomes(
        passed=6 if outcome == "pass" else 3,
        failed=0 if outcome == "pass" else 3,
    )
    if outcome == "fail":
        result.stdout.fnmatch_lines(["*ValueError: first batch failure*"])
    elif outcome == "cancel" and sys.version_info >= (3, 9):
        result.stdout.fnmatch_lines(["*CancelledError: Test took too long*"])
