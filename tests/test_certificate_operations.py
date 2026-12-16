"""Behaviour tests for the authority's owned certificate operations boundary."""

from __future__ import annotations

import asyncio
import threading

import pytest

from auth_guide.certificate_operations import CertificateOperations, CertificateOperationsClosedError


@pytest.mark.anyio
async def test_certificate_operations_run_work_through_an_owned_started_worker() -> None:
    operations = CertificateOperations()

    with pytest.raises(CertificateOperationsClosedError):
        await operations.call(threading.get_ident)

    await operations.start()
    worker_thread_id = await operations.call(threading.get_ident)

    assert worker_thread_id != threading.get_ident()

    await operations.aclose()

    with pytest.raises(CertificateOperationsClosedError):
        await operations.call(threading.get_ident)


def test_async_operation_runs_on_worker_and_propagates_cancellation():
    async def exercise():
        main_thread = threading.get_ident()
        started = asyncio.Event()
        stopped = asyncio.Event()
        main_loop = asyncio.get_running_loop()
        async with CertificateOperations() as operations:

            async def work():
                assert threading.get_ident() != main_thread
                main_loop.call_soon_threadsafe(started.set)
                try:
                    await asyncio.Event().wait()
                finally:
                    main_loop.call_soon_threadsafe(stopped.set)

            task = asyncio.create_task(operations.call_async(work))
            await started.wait()
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            await asyncio.wait_for(stopped.wait(), 1)

    asyncio.run(exercise())
