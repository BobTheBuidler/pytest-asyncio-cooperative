"""The scheduler must sleep until work or its next deadline is ready."""

import json

import pytest


@pytest.mark.parametrize("cancel", [False, True])
def test_waits_for_work_and_awaits_cancelled_cleanup(pytester, cancel):
    pytester.makeini(
        """
        [pytest]
        max_asyncio_tasks = 4
        asyncio_task_timeout = 1
    """
    )
    pytester.makeconftest(
        """
        import asyncio
        import json
        from pathlib import Path
        import time

        original_wait = asyncio.wait
        timeouts = []
        cleanup = []
        started = None

        async def measured_wait(*args, **kwargs):
            timeouts.append(kwargs["timeout"])
            return await original_wait(*args, **kwargs)

        def pytest_sessionstart(session):
            global started
            started = time.monotonic()
            asyncio.wait = measured_wait

        def pytest_sessionfinish(session, exitstatus):
            asyncio.wait = original_wait
            Path("wait.json").write_text(json.dumps({
                "timeouts": timeouts,
                "cleanup": cleanup,
                "elapsed": time.monotonic() - started,
            }))
    """
    )
    if cancel:
        pytester.makepyfile(
            """
            import asyncio
            import pytest
            from conftest import cleanup

            @pytest.mark.asyncio_cooperative
            async def test_deadline():
                try:
                    await asyncio.Event().wait()
                finally:
                    await asyncio.sleep(0.2)
                    cleanup.append("finished")
        """
        )
    else:
        pytester.makepyfile(
            """
            import asyncio
            import pytest
            from conftest import cleanup

            @pytest.mark.parametrize("case", range(4))
            @pytest.mark.asyncio_cooperative
            async def test_ready(case):
                await asyncio.sleep(0.2)
                cleanup.append(case)
        """
        )
    result = pytester.runpytest()
    result.assert_outcomes(passed=0 if cancel else 4, failed=1 if cancel else 0)
    measured = json.loads(pytester.path.joinpath("wait.json").read_text())
    assert measured["timeouts"][0] == 1
    assert len(measured["timeouts"]) <= 3
    assert all(timeout is None or timeout >= 0 for timeout in measured["timeouts"])
    if cancel:
        assert measured["timeouts"][-1] is None
        assert measured["elapsed"] >= 1.2
        assert measured["cleanup"] == ["finished"]
    else:
        assert measured["elapsed"] >= 0.2
        assert sorted(measured["cleanup"]) == list(range(4))
